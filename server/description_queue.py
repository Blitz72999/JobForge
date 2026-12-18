# Background enrichment for Windows. Queue membership follows current job records,
# so deleting or protecting a job also cancels its pending work without a migration.
import logging
import time
from collections import Counter
from hashlib import sha256
from threading import Event, Thread
from xml.etree.ElementTree import ParseError

import httpx
from fastapi import HTTPException
from pydantic import Field
from sqlalchemy import select

from . import enrichment, expiration
from .db import Record, Session, add, audit, latest
from .employer_pages import DAY, SITES, Interrupted, PublicPages
from .job_management import corrected, reparse
from .profile import Input
from .workflow import mutex, search_lock, settings

wake = Event()
paused = Event()
active = None
PREF = "description_queue"
BATCH = 24


def jobs(db):
    # Filter in SQLite before decoding potentially thousands of unrelated descriptions.
    return db.scalars(
        select(Record)
        .where(Record.kind == "job", Record.body["source"].as_string() == "Adzuna")
        .order_by(Record.id)
    )


def status(row, config, now):
    job = row.body
    if job.get("fullDescription"):
        return "complete"
    if not enrichment.eligible(job) or expiration.availability(job, row.stamp, config)[
        "label"
    ].startswith("Expired"):
        return "protected"
    if enrichment.role(job)[0] not in SITES:
        return "unsupported"
    if row.id == active:
        return "processing"
    info = job.get("employerCheck", {})
    if info.get("attempts", 0) >= 3:
        return "unavailable"
    return "retry" if info.get("after", 0) > now else "waiting"


def summary(db):
    config = settings(db)
    now = time.time()
    counts = Counter(status(row, config, now) for row in jobs(db))
    return dict(counts=counts, paused=latest(db, PREF).get("paused", False))


def group_key(job):
    # Identical syndicated excerpts can share a review, but the user must still
    # confirm which individual locations correspond to the employer posting.
    return (*enrichment.role(job), job["description"])


def review_groups(db):
    config = settings(db)
    groups = {}
    for row in jobs(db):
        j = row.body
        if status(row, config, time.time()) in ("protected", "complete") or not j.get(
            "description"
        ):
            continue
        group = groups.setdefault(
            group_key(j),
            dict(
                company=j["company"],
                title=j["title"],
                excerpt=j["description"],
                jobs=[],
                options={},
            ),
        )
        group["jobs"].append(dict(id=row.id, location=j["location"], stamp=row.stamp))
        for option in j.get("employerCheck", {}).get("options", []):
            group["options"][option["url"]] = option
    result = []
    for group in groups.values():
        if len(group["jobs"]) > 1 or group["options"]:
            group["options"] = list(group["options"].values())
            group["token"] = review_token(group)
            result.append(group)
    return sorted(result, key=lambda g: -len(g["jobs"]))


def review_token(group):
    # Invalidate a pending confirmation if locations or group membership changed.
    return sha256(
        repr((enrichment.role(group), group["excerpt"], group["jobs"])).encode()
    ).hexdigest()


class Approval(Input):
    ids: list[int] = Field(min_length=1, max_length=500)
    token: str
    description: str = Field(min_length=1, max_length=48000)
    url: str = ""


def approve(db, request):
    # Validate the group and the exact employer text again under the write lock.
    # Never trust an arbitrary client URL as a source for a reviewed description.
    group = next((g for g in review_groups(db) if g["token"] == request.token), None)
    if not group or not set(request.ids).issubset({j["id"] for j in group["jobs"]}):
        raise HTTPException(409, "The listings changed. Reload the group and review again.")
    text = request.description.strip()
    if len(text) <= len(group["excerpt"]):
        raise HTTPException(422, "Provide a longer, complete job description.")
    if request.url and not any(
        o["url"] == request.url and o["description"].strip() == text for o in group["options"]
    ):
        raise HTTPException(409, "The employer posting changed. Review again.")
    for identity in set(request.ids):
        row = db.get(Record, identity)
        job = row.body
        try:
            fields = reparse(job, text)
        except ValueError as exc:
            raise HTTPException(422, "Check the posting for invalid fields.") from exc
        origin = dict(excerpt=job["description"])
        if request.url:
            origin.update(url=request.url, source=job["company"] + " careers · reviewed")
        row.body = dict(
            job,
            **fields,
            employerCheck={},
            fullDescription=True,
            enrichment=origin,
            manualFields=sorted(corrected(job) | {"description"}),
        )
    message = f"Adzuna · Applied reviewed description to {len(set(request.ids))} listings"
    audit(db, message)
    return dict(message=message)


def control(db, action):
    # Manual runs still honor cooldowns. A deliberate retry can reopen exhausted
    # jobs after a day, without sending any requests for unsupported employers.
    if action in ("pause", "resume"):
        value = action == "pause"
        add(db, PREF, {"paused": value})
        if value:
            paused.set()
        else:
            paused.clear()
    if action == "run":
        if latest(db, PREF).get("paused"):
            return "Resume employer checks first."
        result = enrichment.enrich(db)
        for row in jobs(db):
            info = row.body.get("employerCheck", {})
            if info.get("attempts", 0) >= 3 and info.get("after", 0) <= time.time():
                row.body = {k: v for k, v in row.body.items() if k != "employerCheck"}
        return result["message"] + " · Employer checks queued for eligible jobs."
    return "Employer checks paused." if action == "pause" else "Employer checks resumed."


def commit(snapshot, donor, reason, options):
    # Never hold a database lock during network I/O. Recheck the original job
    # and pause flag under a write lock before replacing any inferred fields.
    identity, stamp, original = snapshot
    with mutex, Session.begin() as db:
        db.connection().exec_driver_sql("BEGIN IMMEDIATE")
        row = db.get(Record, identity)
        if (
            not row
            or row.kind != "job"
            or row.stamp != stamp
            or row.body != original
            or paused.is_set()
            or latest(db, PREF).get("paused")
            or not enrichment.eligible(row.body)
        ):
            return False
        job = row.body
        if donor:
            try:
                fields = reparse(job, donor["description"])
            except ValueError:
                reason = "The employer description could not be parsed."
            else:
                row.body = dict(
                    job,
                    **fields,
                    fullDescription=True,
                    manualFields=sorted(corrected(job)),
                    employerCheck={},
                    enrichment=dict(
                        source=job["company"] + " careers",
                        url=donor["url"],
                        excerpt=job["description"],
                    ),
                )
                return True
        attempts = job.get("employerCheck", {}).get("attempts", 0) + 1
        row.body = dict(
            job,
            employerCheck=dict(
                attempts=attempts,
                options=options,
                reason=reason,
                after=time.time() + (3 * DAY if attempts == 2 else DAY),
            ),
        )
        return False


def batch(pages, stop):
    global active
    if paused.is_set() or search_lock.locked():
        return
    with Session() as db:
        if latest(db, PREF).get("paused"):
            return
        config = settings(db)
        now = time.time()
        todo = []
        peers = Counter()
        # One employer page cannot establish which of two identical postings
        # in the same city it represents. Offer it for explicit review instead.
        for row in jobs(db):
            state = status(row, config, now)
            if state in {"waiting", "retry", "unavailable"}:
                peers[group_key(row.body), enrichment.place(row.body)] += 1
            if state == "waiting" and len(todo) < BATCH:
                todo.append((row.id, row.stamp, row.body))
    # One audit summary invalidates the dashboard snapshot for the whole batch.
    updated = checked = 0
    try:
        for snapshot in todo:
            if paused.is_set() or stop.is_set() or search_lock.locked():
                break
            active = snapshot[0]
            try:
                job = snapshot[2]
                donor, reason, options = pages.lookup(job)
                if donor and peers[group_key(job), enrichment.place(job)] > 1:
                    donor, reason = (
                        None,
                        "Several saved listings could match the same employer posting.",
                    )
            except Interrupted:
                break
            except (
                httpx.HTTPError,
                ValueError,
                ParseError,
                KeyError,
                TypeError,
                AttributeError,
                RecursionError,
            ):
                options = []
                donor, reason = None, "Public job data was unavailable or unreadable."
            if stop.is_set() or paused.is_set():
                break
            updated += commit(snapshot, donor, reason, options)
            checked += 1
    finally:
        active = None
        if checked:
            with mutex, Session.begin() as db:
                audit(db, f"Adzuna employer checks · {checked} checked · {updated} enriched")


def start(stop):
    with Session() as db:
        if latest(db, PREF).get("paused"):
            paused.set()
        else:
            paused.clear()
    wake.clear()

    def loop():
        # Pause interrupts pacing as well as the next request. The desktop stop
        # event also interrupts idle waits so shutdown does not wait five minutes.
        pages = PublicPages(lambda seconds: stop.wait(seconds) or paused.is_set())
        due = time.monotonic() + 10
        while not stop.wait(1):
            if time.monotonic() < due and not wake.is_set():
                continue
            wake.clear()
            try:
                batch(pages, stop)
            except Exception:
                logging.getLogger(__name__).error("Employer checks interrupted. Will retry.")
            due = time.monotonic() + 300

    worker = Thread(target=loop, name="JobForge employer descriptions", daemon=True)
    worker.start()
    return worker
