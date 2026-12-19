# Desktop-only document queue. Recompute recommendations from the current
# verified profile, rather than assuming a job qualified when imported.
import logging
import re
from datetime import date
from threading import Event, Lock, Thread

from fastapi import HTTPException
from pydantic import Field
from sqlalchemy import func, select, text

from . import desktop, expiration, workflow
from .db import Record, Session, add, audit, latest, now, rows
from .jobs import STATE_NAMES, STATUSES, match
from .materials import Options, compose, default_tone
from .profile import Input

wake = Event()
worker_lock = Lock()
active = None
pending = 0
DAY = "preparation_day"


class Selection(Input):
    ids: list[int] = Field(min_length=1)


def automatic(s):
    return s["autoPrepare"] and s["autonomy"] in ("Semi-autonomous", "Advanced assisted")


def usage(db):
    day = date.today().isoformat()
    value = latest(db, DAY)
    return value if value.get("date") == day else dict(date=day, automatic=0, completed=0, failed=0)


def status(db):
    return {**usage(db), "processing": active, "pending": pending}


def missing(job):
    resume = "Federal resume" if workflow.federal(job) else "Resume"
    return [kind for kind in (resume, "Cover letter") if kind not in job["drafts"]]


def domestic(place):
    # Check the trailing state in each advertised location. A city named
    # Georgia or a standalone international country code is ambiguous.
    for part in re.split(r"[;|/•\n]|\s+[-–—]\s+", place):
        text = re.sub(r"\b(?:remote|hybrid|on[- ]?site)\b|[()]", "", part, flags=re.I).strip(", -")
        region = re.sub(r"\s+\d{5}(-\d{4})?$", "", text.split(",")[-1].strip())
        if region.casefold() in STATE_NAMES_LOWER:
            return True
        code = region.split(" ")[-1]
        if code in STATE_NAMES and (text != code or code not in AMBIGUOUS):
            return True
    return False


STATE_NAMES_LOWER = {name.casefold() for name in STATE_NAMES.values()}
AMBIGUOUS = set("CA IN DE IL CO ID AL AR MA MD ME PA MN GA KY LA NE TN VA AS".split())


def visible(job, s):
    # Temporary search text and pagination only scope explicit batches. Keep
    # the saved country and active-clearance exclusions for unattended work.
    if s["prepareUS"]:
        country = job.get("country", "").replace(".", "").lower().strip()
        place = job.get("location", "").replace(".", "")
        if country:
            if country not in {
                "us",
                "usa",
                "united states",
                "united states of america",
                "pr",
                "gu",
                "vi",
                "mp",
                "as",
                "puerto rico",
                "guam",
                "american samoa",
                "northern mariana islands",
                "us virgin islands",
            }:
                return False
        elif not (
            re.search(r"\b(?:United States|USA|US)\b", place, re.I)
            or (
                job["source"] == "Adzuna"
                and not job.get("manualEntry")
                and re.match(r"https://www\.adzuna\.com/(?:land|details)/", job.get("url", ""))
            )
            or domestic(place)
        ):
            return False
    if s["prepareHideClearance"]:
        text = "\n".join(
            job.get(k, "")
            for k in ("title", "description", "required", "specialized", "clearance", "eligibility")
        )
        for line in re.split(r"[\n;•]|[.!?]\s+", text.lower()):
            if re.search(
                r"\b(?:obtain|eligible|preferred|optional|not required|no clearance)\b", line
            ):
                continue
            line = line.replace("active directory", "").replace("active duty", "")
            held = re.search(
                r"\b(?:active|current|existing|already|valid|must (?:have|hold|possess)|prior to hire|day one)\b",
                line,
            )
            level = re.search(r"\b(?:clearances?|secret|ts/sci|ts/poly)\b", line)
            if held and level and abs(held.start() - level.start()) < 95:
                return False
    return True


def score(row, p, s, manual):
    job = row.body
    if (
        not p.get("verified")
        or job["status"] not in STATUSES[:4]
        or job.get("applied")
        or job.get("submitted")
        or not missing(job)
        or (job["source"] == "Adzuna" and not job.get("fullDescription"))
    ):
        return None
    label = expiration.availability(job, row.stamp, s)["label"]
    if label.startswith("Expired"):
        return None
    if not manual and (
        not automatic(s)
        or job.get("holdAutomaticDrafts")
        or job.get("prepareFailed") == date.today().isoformat()
        or (s["hidePossible"] and label == "Possibly expired")
        or not visible(job, s)
    ):
        return None
    report = match(job, p, s)
    if (
        report["score"] is not None
        # Unattended work follows the same area rule as Recommended Jobs.
        # Explicit user batches still use the normal review checks.
        and (manual or report["nearby"])
        and report["score"] >= s["threshold"]
        and report["recommendation"] != "Skip"
    ):
        return report["score"]
    return None


def enqueue(db, selection):
    # Save only intent on each job. A reset or deletion removes that job's
    # request, and a new job cannot inherit an old batch via a reused ID.
    p = workflow.profile(db)
    s = workflow.settings(db)
    count = 0
    for row in db.scalars(
        select(Record).where(Record.kind == "job", Record.id.in_(set(selection.ids)))
    ):
        if not row.body.get("prepareRequested") and score(row, p, s, True) is not None:
            row.body = dict(row.body, prepareRequested=True)
            count += 1
    if not count:
        raise HTTPException(409, "No additional eligible jobs need documents. Refresh the list.")
    audit(db, f"Requested document preparation for {count} jobs")
    return {"count": count}


def candidates(db):
    s = workflow.settings(db)
    p = latest(db, "profile")
    if not p.get("verified"):
        return []
    query = select(Record).where(Record.kind == "job")
    # A manual-only scan is usually empty. Use indexed IDs rather than
    # parsing the JSON body and draft history of every saved job.
    requested = "SELECT job FROM job_changes WHERE requested=1"
    if automatic(s):
        requested += " UNION SELECT job FROM job_changes WHERE status IN ('Discovered','Shortlisted','Preparing','Ready for review')"
    query = query.where(Record.id.in_(text(requested)))
    work = []
    for row in db.scalars(query.execution_options(yield_per=100)):
        manual = bool(row.body.get("prepareRequested"))
        value = score(row, p, s, manual)
        if manual or value is not None:
            work.append((manual, value or 0, row.id))
    return sorted(work, reverse=True)


def finish(db, row, manual, failed=False):
    # Count one position, even if both documents were missing. A failed
    # package never saves a half-written resume or consumes a daily slot.
    today = usage(db)
    today["failed" if failed else "completed"] += 1
    if not failed and not manual:
        today["automatic"] += 1
    add(db, DAY, today)
    row.body = dict(row.body, prepareRequested=False, prepareFailed=today["date"] if failed else "")
    if failed:
        audit(db, f"Document preparation failed for job {row.id}. Retry from Recommended Jobs.")
    else:
        if row.body["status"] == "Ready for review":
            # Replenishing a missing document on an already-ready job should
            # produce a fresh bell event without a fictitious status change.
            row.body = dict(row.body, reviewPackageAt=now())
        else:
            workflow.change(db, row, status="Ready for review")
        audit(db, f"Documents ready for review · {row.body['title']} · {row.body['company']}")


def prepare(identity, stop):
    global active
    # Snapshot inputs without holding a write transaction during local AI.
    with Session() as db:
        row = db.get(Record, identity)
        if not row or row.kind != "job":
            return
        job = row.body
        manual = bool(job.get("prepareRequested"))
        profile = rows(db, "profile", 1).first()
        s = workflow.settings(db)
        if not profile or score(row, profile.body, s, manual) is None:
            if manual:
                with workflow.mutex, Session.begin() as tx:
                    tx.connection().exec_driver_sql("BEGIN IMMEDIATE")
                    current = tx.get(Record, identity)
                    if current and current.body == job:
                        current.body = dict(job, prepareRequested=False)
                        audit(tx, f"Skipped job {identity} after eligibility changed")
            return
        if not manual and usage(db)["automatic"] >= s["prepareLimit"]:
            return
        fed = workflow.federal(job)
    active = identity
    drafts = []
    failed = False
    try:
        for kind in missing(job):
            if stop.is_set():
                return
            opt = Options(
                kind=kind,
                mode=s["prepareMode"],
                tone=default_tone(s, fed) if kind == "Cover letter" else "Professional",
            )
            drafts.append(dict(compose(profile.body, job, s, opt), profileId=profile.id))
    except Exception:
        failed = True
    # The user may edit a draft, change settings or archive the posting
    # during inference. Discard stale results and rescan the latest state.
    with workflow.mutex, Session.begin() as db:
        db.connection().exec_driver_sql("BEGIN IMMEDIATE")
        current = db.get(Record, identity)
        version = rows(db, "profile", 1).first()
        if (
            stop.is_set()
            or not current
            or current.kind != "job"
            or current.stamp != row.stamp
            or current.body != job
            or not version
            or version.id != profile.id
            or workflow.settings(db) != s
            or score(current, version.body, s, manual) is None
            or (not manual and usage(db)["automatic"] >= s["prepareLimit"])
        ):
            return
        if not failed:
            for draft in drafts:
                workflow.save_draft(db, current, draft)
        finish(db, current, manual, failed)
    if not failed:
        desktop.notify_ready(s, fed)


def batch(stop):
    global active, pending
    with worker_lock:
        with Session() as db:
            work = candidates(db)
        pending = len(work)
        try:
            for manual, _, identity in work:
                if stop.is_set() or wake.is_set() or workflow.search_lock.locked():
                    break
                with Session() as db:
                    config = workflow.settings(db)
                    if not manual and (
                        not automatic(config) or usage(db)["automatic"] >= config["prepareLimit"]
                    ):
                        break
                pending -= 1
                prepare(identity, stop)
                active = None
        finally:
            active = None


def start(stop):
    # Imports, edits and enrichment all append activity in the same transaction.
    # Only rescore when that marker changes, on startup or at local midnight.
    def loop():
        last = None
        while not stop.wait(2):
            try:
                if workflow.search_lock.locked():
                    continue
                with Session() as db:
                    marker = (date.today(), db.scalar(select(func.max(Record.id))))
                if marker != last or wake.is_set():
                    wake.clear()
                    batch(stop)
                    last = marker
            except Exception:
                logging.getLogger(__name__).error("Document queue interrupted. Retrying.")
                stop.wait(20)

    worker = Thread(target=loop, name="JobForge document preparation", daemon=True)
    worker.start()
    return worker
