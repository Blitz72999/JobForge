# Coordinates imports, draft creation and application state changes. Manual searches enter
# through main.search and background work enters through schedule.
import time
from datetime import date
from threading import Event, Lock, RLock, Thread

from fastapi import HTTPException
from sqlalchemy import select, text

from . import adzuna_fields, desktop, enrichment, expiration
from .aggregators import (
    SourceError,
    batch_report,
    plan_hint,
    private_search,
    query_plan,
    recent_first,
    save_progress,
)
from .db import Record, Session, add, audit, latest, now, rows
from .expanded import ExpandedSearch
from .feeds import IncompleteSearch, fetch, smart_details
from .job_management import corrected, missing, reparse
from .jobs import (
    BOARD_NAMES,
    IT_SERIES,
    OLD_BOARDS,
    STATUSES,
    JobIndex,
    Settings,
    ingest,
    it_role,
    key,
    match,
)
from .materials import compose

mutex = RLock()


# Overlay stored choices on current defaults so existing installations can gain new fields
# without losing their settings.
def settings(db):
    saved = latest(db, "settings")
    defaults = Settings().model_dump()
    if saved and "autoFeeds" not in saved and not saved.get("boards", "").strip():
        saved = {**saved, "boards": defaults["boards"]}
    if (
        saved.get("boardVersion", 1) < 2
        and {line.strip() for line in saved.get("boards", "").splitlines() if line.strip()}
        == OLD_BOARDS
    ):
        saved = {**saved, "boards": defaults["boards"]}
    return {**defaults, **saved}


def federal(j):
    if j.get("sector"):
        return j["sector"] == "Federal"
    return bool(j["series"] or j["grade"] or j["source"] == "USAJOBS")


# Require a verified record before drafting. Unsaved text in the profile editor is never a
# source for application documents.
def profile(db):
    p = latest(db, "profile")
    if not p or not p.get("verified"):
        raise HTTPException(409, "Review and verify your master resume first.")
    return p


def report(db, r):
    j = r.body
    return dict(
        r.public(), report=match(j, latest(db, "profile"), settings(db)), federal=federal(j)
    )


# Keep the current status and its history together. Marking a job Applied captures what the
# user had at that point and never submits a form.
def change(db, r, *, log_transition=True, **values):
    j = r.body
    status = values.get("status", j["status"])
    if status not in STATUSES:
        raise HTTPException(422, "Unknown status")
    if status != j["status"]:
        if status == "Applied" and j["applied"]:
            raise HTTPException(409, "Already recorded as applied.")
        if status == "Applied":
            values.update(
                applied=values.get("applied") or date.today().isoformat(),
                submitted=dict(
                    drafts=j["drafts"],
                    answers=j["answers"],
                    report=match(j, latest(db, "profile"), settings(db)),
                ),
            )
        if status in ("Discovered", "Shortlisted"):
            values.setdefault("saved", status == "Shortlisted")
        values["history"] = j["history"] + [dict(status=status, stamp=now())]
        if log_transition:
            audit(db, "Application moved to " + status)
    r.body = dict(j, **values)


# Append a revision and update the current draft in one transaction. Document History reads the
# revision while the studio opens the current copy.
def save_draft(db, r, d):
    if d["kind"] == "Federal resume":
        d["pages"] = min(2, d["pages"])
    stamp = now()
    d = dict(d, updated=stamp, generatedAt=d.get("generatedAt") or stamp)
    add(db, "revision", dict(job=r.id, **d))
    change(
        db,
        r,
        drafts={**r.body["drafts"], d["kind"]: d},
        status="Preparing"
        if r.body["status"] in ["Discovered", "Shortlisted"]
        else r.body["status"],
    )
    audit(db, d["kind"] + (" approved" if d["approved"] else " drafted"))


# Compose one document for the selected job, then pass it through the same history writer as a
# full package.
def generate(db, r, opt, *, retry_ollama=False):
    version = rows(db, "profile", 1).first()
    config = settings(db)
    if retry_ollama and (
        not config.get("model") or (opt.kind != "Cover letter" and opt.mode == "Conservative")
    ):
        raise HTTPException(409, "Select a local model and a writing mode before retrying.")
    d = compose(profile(db), r.body, config, opt, retry_ollama=retry_ollama)
    # A failed explicit retry must never replace a previously saved draft
    # or its approval with fallback text, including on a model outage.
    if retry_ollama and not d["generated"]:
        raise HTTPException(409, d["writingIssue"] + " Your current draft is unchanged.")
    save_draft(db, r, dict(d, profileId=version.id))


search_lock = Lock()


# Take the search lock once for the whole run. A scheduled tick arriving during manual
# discovery should not spend the same budget twice.
def discover(
    s,
    keyword="",
    scheduled=False,
    sector="",
    series="",
    location="",
    nationwide=False,
    restart=False,
):
    if not search_lock.acquire(blocking=False):
        return {"count": 0, "errors": ["Another search is running. Try again when it finishes."]}
    try:
        return _discover(s, keyword, scheduled, sector, series, location, nationwide, restart)
    finally:
        search_lock.release()


def discovered_boards(db):
    # Use one gate for both scheduled and manual searches. Discovery never
    # enables paid providers or edits the user's configured board list.
    prefs = latest(db, "description_queue")
    if prefs.get("discover", True) and prefs.get("boards_enabled", True):
        return list(latest(db, "verified_employer_boards").values())
    return []


def repair_description(row, job):
    # On a repeat feed hit extend the same posting only when the prior
    # description survives intact. Never replace user edits or application data.
    old = row.body
    if old.get("manualEntry") or old["source"] != job.source or "description" in corrected(old):
        return
    if not (
        (job.requisition and job.requisition == old.get("requisition"))
        or (job.url and job.url == old.get("url"))
    ):
        return
    if len(job.description) <= len(old["description"]) or old["description"] not in job.description:
        return
    changes = reparse(old, job.description)
    if (
        job.required
        and "required" not in corrected(old)
        and old.get("required", "") in job.required
    ):
        changes["required"] = job.required
    row.body = dict(old, **changes)


def repair_federal(row, job):
    # A repeat search is the first opportunity to recover codes discarded
    # by older imports. Limit updates to this announcement and preserve
    # explicit corrections, including values intentionally cleared by hand.
    old = row.body
    if old.get("manualEntry") or not (
        (job.url and job.url == old.get("url"))
        or (job.requisition and job.requisition == old.get("requisition"))
    ):
        return
    manual = corrected(old)
    changes = {}
    # Upgrade saved summaries on the next matching refresh. Missing sections
    # in a later response must not erase an earlier, more complete posting.
    for k in ("howToApply", "documents", "assessment", "education", "specialized"):
        if k in job._provided and k not in manual:
            changes[k] = getattr(job, k)
    if (
        "description" not in manual
        and job.description
        and job.description != old.get("description")
    ):
        headings = (
            "Summary",
            "Duties",
            "Requirements",
            "Qualifications",
            "Education",
            "How you will be evaluated",
        )

        def blocks(text):
            return {
                part.split("\n", 1)[0]: part
                for part in text.split("\n\n")
                if part.split("\n", 1)[0] in headings
            }

        sections = blocks(old.get("description", ""))
        # Older versions concatenated summary and qualifications without
        # headers. Preserve the summary if this response omits it.
        if not sections and old.get("description"):
            summary = old["description"].removesuffix(old.get("specialized") or "").strip()
            if summary:
                sections["Summary"] = "Summary\n" + summary
        sections.update(blocks(job.description))
        description = "\n\n".join(sections[h] for h in headings if h in sections)[:50000]
        if description and description != old.get("description"):
            # Refresh inferred skills while retaining structured fields and user edits.
            refreshed = reparse(old, description)
            for field in (
                "description",
                "skills",
                "required",
                "experience",
                "preferred",
                "clearance",
                "citizenship",
                "substitution",
            ):
                if field in refreshed:
                    changes[field] = refreshed[field]
    for k in ("travel", "country", "series", "grade", "schedule", "employment", "appointment"):
        value = getattr(job, k)
        if k in manual or missing(value):
            continue
        # A structured field can replace an earlier text guess, including
        # "part-time" from a qualification about prorating past employment.
        supplied = k in job._provided
        if k in ("grade", "schedule", "employment", "appointment") and not supplied:
            continue
        if (
            missing(old.get(k))
            or k in ("schedule", "appointment", "employment")
            or (k == "series" and old[k].endswith("00") and value[:2] == old[k][:2])
        ):
            changes[k] = value
    if changes:
        # Legacy rows use their own protected-field policy. Adding a partial
        # sourceFields list would silently unlock other structured fields.
        if "sourceFields" in old:
            changes["sourceFields"] = sorted(
                set(old["sourceFields"]) | (set(changes) & job._provided)
            )
        if any(old.get(k) != v for k, v in changes.items()):
            row.body = dict(old, **changes, manualFields=sorted(manual), analysis=None)


def import_rows(db, jobs, board):
    # Read only company strings from the small change table. Large JSON
    # bodies are needed only for plausible matches and the current board's
    # inventory. Chunk IDs to stay below SQLite parameter limits.
    names = {key(j.company) for j in jobs}
    ids = [
        i
        for i, company, source in db.execute(
            text("SELECT job,company,provider FROM job_changes WHERE provider IS NOT NULL")
        )
        if (board and source == board) or key(company or "") in names
    ]
    return sorted(
        (
            row
            for start in range(0, len(ids), 800)
            for row in db.scalars(
                select(Record).where(Record.id.in_(ids[start : start + 800]), Record.kind == "job")
            )
        ),
        key=lambda r: -r.id,
    )


# Fetch outside the write transaction, then persist jobs and search progress together.
def _discover(s, keyword, scheduled, sector, series, location, nationwide, restart):
    new = 0
    new_federal = 0
    errors = []
    reports = []
    duplicate_postings = []
    lines = [line.strip() for line in s["boards"].splitlines() if line.strip()]
    # Verified employer boards participate in the usual import, IT filtering,
    # provider pause and duplicate checks. Keep metered sources independent.
    if sector != "Federal":
        with Session() as db:
            lines.extend(discovered_boards(db))
    if sector == "Federal":
        lines = [line for line in lines if line.startswith("USAJOBS ")]
        if series == "all":
            lines = ["USAJOBS " + code for code in IT_SERIES]
        elif series or not lines:
            lines = ["USAJOBS " + (series or "2210")]
    elif sector == "Private":
        lines = [line for line in lines if not line.startswith("USAJOBS ")]
    paused = s.get("pausedFeeds", [])
    if sector == "Federal" and "USAJOBS" in paused:
        return {"count": 0, "errors": ["Enable USAJOBS in Job Source Settings."]}
    sources = [(line, False) for line in dict.fromkeys(lines) if line.split()[0] not in paused]
    if sector != "Federal" and (not scheduled or s["scheduleApis"]):
        sources.extend((name, True) for name in ("JSearch", "Adzuna") if s[name])
    if not sources and not scheduled:
        return {"count": 0, "errors": ["Enable a source in Job Source Settings."]}
    for line, metered in sources:
        complete = True
        detail = ""
        plan = None
        expanded = None
        try:
            if metered and s[line + "Expanded"]:
                expanded = ExpandedSearch(s, keyword, location, nationwide, restart, line)
                jobs = expanded.run()
                detail = " · " + expanded.report()
                errors.extend(line + " · " + e for e in expanded.errors)
            elif metered:
                plan = query_plan(line, s, keyword, location, nationwide, restart)
                if "recent" in plan:
                    jobs = recent_first(s, plan, line)
                else:
                    if plan.get("done") or plan.get("paused"):
                        reports.append(line + " · " + plan_hint(line, plan))
                        continue
                    jobs, pages, more = private_search(line, s, keyword, location, plan=plan)
                    if s["singleApiRequest"]:
                        detail = f" · 1 request · {len(jobs)} readable"
                        if line == "JSearch":
                            detail += f" · {pages} {'credit' if pages == 1 else 'credits'} reserved"
                        if more:
                            detail += " · more available"
                    else:
                        detail = (
                            f" · {pages} page"
                            + ("s" if pages != 1 else "")
                            + (" · page limit reached" if more else "")
                        )
            else:
                jobs = fetch(line, keyword)
        except IncompleteSearch as exc:
            complete = False
            jobs = exc.jobs
            errors.append(line + " · " + str(exc))
        except SourceError as exc:
            errors.append(line + " · " + str(exc))
            continue
        except Exception as exc:
            status = getattr(getattr(exc, "response", None), "status_code", None)
            errors.append(
                line[:100]
                + " · "
                + (f"HTTP {status}" if status else "check board, network or credentials")
            )
            continue
        board = line.split()[0] in expiration.BOARDS
        if board:
            inventory = getattr(jobs, "inventory", None)
            if inventory is None:
                inventory = {job.requisition for job in jobs if job.requisition}
            complete = complete and getattr(jobs, "complete", True)
        if line.startswith("SmartRecruiters ") and jobs:
            with Session() as db:
                known = {
                    r.body["requisition"]
                    for r in rows(db, "job")
                    if r.body["source"] == "SmartRecruiters"
                }
            jobs, missed = smart_details(line.split()[1], jobs, known)
            if missed:
                complete = False
                errors.append(
                    f"{line} · {missed} posting details unavailable. Retry on next refresh."
                )
        before = new
        eligible = expired = 0
        with mutex, Session.begin() as db:
            db.connection().exec_driver_sql("BEGIN IMMEDIATE")
            if expanded:
                expanded.save(db)
            if plan:
                save_progress(db, plan)
                if "recent" in plan:
                    detail = " · " + batch_report(plan, line)
                else:
                    detail = " · " + plan_hint(line, plan) + detail
                    if plan.get("pending", {}).get("done"):
                        detail += " · US next" if plan["local"] else " · end of results"
            records = (
                import_rows(db, jobs, line.split()[0] if board else "") if jobs or board else []
            )
            terms = {}
            if board:
                expiration.observe(records, line, inventory, complete)
            existing = JobIndex(records) if jobs else None
            for job in jobs:
                j = job.model_dump()
                if not it_role(j):
                    continue
                if (
                    not board
                    and s["autoCleanup"]
                    and expiration.availability(dict(j, sourceFields=job._provided), None, s)["due"]
                ):
                    expired += 1
                    continue
                eligible += 1
                r, created = ingest(db, job, existing)
                term = job._search_term or keyword or (s["apiQuery"] if metered else "")
                bucket = terms.setdefault(term, {"seen": 0, "added": 0})
                bucket["seen"] += 1
                bucket["added"] += int(created)
                if created and term:
                    r.body = dict(r.body, discoveryTerm=term)
                if created and board and job.source == line.split()[0]:
                    r.body = dict(r.body, listingBoard=line, boardSeen=date.today().isoformat())
                if not created:
                    expiration.refresh_dates(r, job)
                    # A duplicate JSearch result can supply new board routes
                    # for older excerpts without replacing the saved job.
                    if (
                        job._board_hints
                        and r.body.get("source", "").split(" · ")[0] == "JSearch"
                        and r.body.get("company") == job.company
                        and not r.body.get("manualEntry")
                    ):
                        r.body = dict(r.body, boardHints=job._board_hints)
                    if job.source.split(" · ")[0] in enrichment.SOURCES:
                        duplicate_postings.append(j)
                    if job.source == r.body["source"] == "Adzuna":
                        adzuna_fields.backfill(r, job)
                    if job.source.split(" · ")[0] in {"Lever", "JSearch"}:
                        repair_description(r, job)
                    if job.source == r.body["source"] == "USAJOBS":
                        repair_federal(r, job)
                    continue
                # preparation.py evaluates committed jobs after enrichment.
                # The same limit covers scheduled and manual discovery.
                new += 1
                if federal(j):
                    new_federal += 1
            # Store counts, never the provider payload or request URL.
            if eligible:
                add(
                    db,
                    "source_stats",
                    dict(provider=line.split()[0], date=date.today().isoformat(), terms=terms),
                )
        name = line.split()[0] + " " + BOARD_NAMES[line] if line in BOARD_NAMES else line
        added = new - before
        if expired:
            detail += f" · {expired} beyond retention skipped"
        reports.append(
            f"{name}{detail} · {eligible} IT jobs found · {added} new · {eligible - added} already imported"
        )
    with mutex, Session.begin() as db:
        db.connection().exec_driver_sql("BEGIN IMMEDIATE")
        if any(not name.startswith("USAJOBS ") for name, _ in sources):
            enrichment.enrich(db, duplicate_postings, automatic=True)
        expiration.cleanup(db, {**s, **latest(db, "settings")}, automatic=True)
        for report in reports:
            audit(db, report)
        audit(
            db,
            ("Scheduled" if scheduled else "Manual")
            + f" search · {new} new jobs, {len(errors)} feed errors"
            + (" · " + ", ".join(e.split(" · ")[0] for e in errors) if errors else ""),
        )
        for error in errors:
            audit(db, error)
        if new:
            # A long refresh may outlive a change to the user's notification settings.
            preferences = {**s, **latest(db, "settings")}
    if new:
        desktop.notify_jobs(preferences, private=new - new_federal, federal=new_federal)
    return {"count": new, "errors": errors, "reports": reports}


# Skip this pass if discovery owns the lock. Returning false tells the timer it still owes a
# check today.
def daily_cleanup():
    if not search_lock.acquire(blocking=False):
        return False
    try:
        with mutex, Session.begin() as db:
            db.connection().exec_driver_sql("BEGIN IMMEDIATE")
            expiration.cleanup(db, settings(db), automatic=True)
        return True
    finally:
        search_lock.release()


# Compare elapsed time with the stored run time so restarting does not reset the interval. Only
# a running service can wake up for a search.
def schedule(stop: Event):
    last_check = None
    while not stop.wait(30):
        try:
            today = date.today()
            if last_check != today and daily_cleanup():
                last_check = today
            with Session.begin() as db:
                s = settings(db)
                if not s["autoFeeds"] or not (
                    s["boards"].strip()
                    or discovered_boards(db)
                    or (s["scheduleApis"] and (s["JSearch"] or s["Adzuna"]))
                ):
                    continue
                if time.time() - latest(db, "run").get("time", 0) < s["interval"] * 3600:
                    continue
                if stop.is_set():
                    return
                add(db, "run", {"time": time.time()})
            discover(s, scheduled=True)
        except Exception:
            with Session.begin() as db:
                audit(db, "Scheduled discovery interrupted. Check settings.")


def start_scheduler(stop: Event):
    worker = Thread(target=schedule, args=(stop,), daemon=True)
    worker.start()
    return worker
