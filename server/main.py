# FastAPI connects buttons to Python. Find the URL in an @app decorator, then follow the
# function immediately below it. The DB dependency supplies a transaction for that request.
import hashlib
import io
import json
import os
import re
import secrets
import zipfile
from contextlib import asynccontextmanager
from datetime import date
from threading import Event
from typing import Literal
from urllib.parse import urlparse

import keyring
from fastapi import Depends, FastAPI, HTTPException, Query, Request, UploadFile
from fastapi.responses import FileResponse, Response
from fastapi.staticfiles import StaticFiles
from pydantic import Field
from sqlalchemy import delete, func, select

from . import (
    ai,
    catalog,
    description_queue,
    desktop,
    enrichment,
    expanded,
    expiration,
    job_management,
    posting_recovery,
    preparation,
    screening,
    skill_review,
)
from .aggregators import KEYS, SourceError, plan_hint, private_search, query_plan, usage
from .aggregators import credentials as read_keys
from .db import ROOT, Record, Session, add, audit, get, latest, migrate, rows
from .export import export
from .federal import matrix
from .jobs import STATUSES, Job, Settings, clear_scores, ingest, same
from .materials import Options, answer, compose, default_tone, ordered
from .profile import Input, Profile, ResumeSections, parse_resume, structured, suggested_updates
from .workflow import (
    change,
    discover,
    federal,
    generate,
    mutex,
    profile,
    save_draft,
    search_lock,
    settings,
    start_scheduler,
)

SESSION = secrets.token_urlsafe(32)
DEMO = os.getenv("JOBFORGE_DEMO") == "1"
PREVIEW = os.getenv("JOBFORGE_PREVIEW", "")


# Upgrade SQLite before serving requests. The scheduler shares the shutdown event with the
# desktop host so a closing window cannot interrupt a running import.
@asynccontextmanager
async def lifespan(app):
    migrate()
    if DEMO:
        from .demo import seed

        with Session.begin() as db:
            seed(db)
    stop = desktop_stop() or Event()
    worker = None if DEMO or PREVIEW else start_scheduler(stop)
    drafting = None if DEMO or PREVIEW else preparation.start(stop)
    descriptions = None if DEMO or PREVIEW else description_queue.start(stop)
    try:
        yield
    finally:
        # Uvicorn drains HTTP requests. Wait for any scheduled import and its
        # database transaction as well before removing the tray icon.
        stop.set()
        if worker:
            worker.join()
        if descriptions:
            descriptions.join()
        if drafting:
            drafting.join()


app = FastAPI(lifespan=lifespan, docs_url=None, redoc_url=None, openapi_url=None)


def desktop_stop():
    if not DEMO and not PREVIEW:
        return getattr(app.state, "desktop_stop", None)


# Yield one database session to a route. The context manager commits on success and rolls back
# when a handler raises an exception.
def session():
    with Session.begin() as db:
        yield db


DB = Depends(session)


def digest(token):
    return hashlib.sha256(token.encode()).hexdigest()


# Firefox authenticates with a paired token. Workspace requests use a session cookie and a
# custom header. Check the caller before dispatching either kind of API request.
@app.middleware("http")
async def protect(req: Request, call_next):
    host = req.headers.get("host", "").lower()
    origin = req.headers.get("origin", "")
    ext = req.url.path.startswith("/api/ext/")
    if host not in {"localhost:3000", "127.0.0.1:3000", PREVIEW} or not host:
        return Response(status_code=403)
    if int(req.headers.get("content-length", 0)) > 5_100_000:
        return Response(status_code=413)
    # Firefox issues an unauthenticated OPTIONS request before its
    # bearer-authenticated fetch. Limit preflight to extension origins and
    # endpoints. The actual request still needs the paired key, never cookies.
    cors = {}
    if ext and origin and not PREVIEW:
        if not re.fullmatch(
            r"moz-extension://[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}", origin, re.I
        ):
            return Response(status_code=403)
        cors = {"Access-Control-Allow-Origin": origin, "Vary": "Origin"}
        if req.method == "OPTIONS":
            if req.headers.get("access-control-request-method") not in ("GET", "POST"):
                return Response(status_code=403)
            return Response(
                status_code=204,
                headers={
                    **cors,
                    "Access-Control-Allow-Methods": "GET, POST",
                    "Access-Control-Allow-Headers": "Authorization, Content-Type",
                    "Access-Control-Max-Age": "600",
                },
            )
    if req.url.path.startswith("/api/"):
        if ext:
            token = req.headers.get("authorization", "").removeprefix("Bearer ")
            with Session() as db:
                paired = latest(db, "pair").get("hash", "")
            if PREVIEW or not paired or not secrets.compare_digest(digest(token), paired):
                return Response(status_code=403, headers=cors)
        elif (
            req.cookies.get("jf_session") != SESSION
            or req.headers.get("x-jobforge") != "1"
            or (
                origin
                and (not urlparse(origin).netloc or urlparse(origin).netloc not in {host, PREVIEW})
            )
        ):
            return Response(status_code=403)
    res = await call_next(req)
    res.headers.update(cors)
    if req.url.path in ("/", "/index.html"):
        res.set_cookie("jf_session", SESSION, httponly=True, samesite="strict")
    res.headers.update(
        {
            "Cache-Control": "no-store",
            "X-Content-Type-Options": "nosniff",
            "Referrer-Policy": "no-referrer",
            "Content-Security-Policy": "default-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data:; object-src 'none'; frame-ancestors 'none'; base-uri 'none'; form-action 'self'",
        }
    )
    return res


class StartupOption(Input):
    enabled: bool


@app.post("/api/desktop/startup")
def set_windows_startup(option: StartupOption):
    stop = desktop_stop()
    if stop is None or stop.is_set():
        raise HTTPException(403, "Only available in the Windows launcher.")
    try:
        desktop.set_startup(option.enabled)
    except OSError as exc:
        raise HTTPException(
            503,
            "Could not update the Windows Startup shortcut. Check folder permissions or rerun setup.",
        ) from exc
    return {"enabled": option.enabled}


@app.post("/api/desktop/stop", status_code=202)
def stop_desktop():
    stop = desktop_stop()
    if stop is None:
        raise HTTPException(403, "Only available in the Windows launcher.")
    stop.set()
    return {"stopping": True}


# Read a slice of the audit trail so a long import history does not inflate every workspace
# refresh.
@app.get("/api/activity")
def activity(
    page: int = Query(1, ge=1),
    size: int = Query(25, ge=1, le=100),
    imports: bool = False,
    through: int | None = Query(None, ge=0),
    db=DB,
):
    # Anchor the history so a scheduled refresh cannot shift entries between pages.
    if through is None:
        through = db.scalar(select(func.max(Record.id)).where(Record.kind == "activity")) or 0
    filters = [Record.kind == "activity", Record.id <= through]
    if not imports:
        filters.append(~Record.body["message"].as_string().startswith("Job imported from "))
    total = db.scalar(select(func.count()).select_from(Record).where(*filters))
    page = min(page, max(1, (total + size - 1) // size))
    items = db.scalars(
        select(Record)
        .where(*filters)
        .order_by(Record.id.desc())
        .offset((page - 1) * size)
        .limit(size)
    )
    return dict(items=[r.public() for r in items], page=page, total=total, through=through)


# Build the view consumed by main.tsx. Scores and availability depend on today's date, the
# latest profile and settings, so compute them when reading jobs.
@app.get("/api/state")
def state(db=DB, request: Request = None):
    s = settings(db)
    p = latest(db, "profile")
    # Older callers still get the complete snapshot. Desktop clients opt
    # into incremental pages as their library grows.
    token = request.headers.get("X-JobForge-Catalog") if request else None
    sync = (
        catalog.plan(db, token, p, s)
        if token is not None and (token or catalog.current(db) > 100)
        else None
    )
    jobs = [] if sync else [catalog.listing(j.public(), j.stamp, p, s) for j in rows(db, "job")]
    return dict(
        catalog=sync,
        demo=DEMO,
        desktop={"startup": desktop.enabled()} if desktop_stop() is not None else None,
        preview=bool(PREVIEW),
        settings=s,
        statuses=STATUSES,
        jobs=jobs,
        jobVersion=job_version(db),
        autofillUpdates=suggested_updates(p),
        profiles=[r.public() for r in rows(db, "profile")],
        files=[r.public() for r in rows(db, "file")],
        answers=[r.public() for r in rows(db, "answer")],
        activity=[],  # The Activity Logs view requests one page at a time.
        paired=bool(latest(db, "pair").get("hash")),
    )


# Keep the original bytes separate from editable fields. Returning parsed text to the editor
# does not make it the verified profile.
@app.post("/api/import")
def upload(file: UploadFile, db=DB):
    raw = file.file.read(5000001)
    name = (file.filename or "").split("/")[-1].split("\\")[-1]
    parsed = parse_resume(name, raw)
    r = add(db, "file", {"name": name}, data=raw)
    audit(db, "Original resume imported for review")
    return resume_draft(parsed, r.id)


# Reuse the immutable bytes without storing a duplicate file or changing
# any verified profile. The editor lets the user select sections to apply.
@app.post("/api/reparse/{id}")
def reparse(id: int, db=DB):
    original = get(db, "file", id)
    return resume_draft(parse_resume(original.body["name"], original.data), id)


def resume_draft(parsed, original_id):
    return dict(
        parsed,
        original=original_id,
        **structured(parsed.get("experience", ""), parsed.get("education", "")),
    )


def download(raw, name):
    return Response(
        raw,
        media_type="application/octet-stream",
        headers={"Content-Disposition": f'attachment; filename="{name}"'},
    )


@app.get("/api/original/{id}")
def original(id: int, db=DB):
    r = get(db, "file", id)
    return download(r.data, "original." + r.body["name"].split(".")[-1].lower())


# Run a read-only review against the form as it looks now. Only verify() can turn accepted
# edits into a profile version.
@app.post("/api/profile/skill-review")
def review_skills(p: skill_review.ResumeEvidence, db=DB):
    return skill_review.suggest(p, settings(db))


# Rebuild the structured employment and education fields without writing a profile. The editor
# handles replacement confirmation.
@app.post("/api/profile/records")
def records(sections: ResumeSections):
    return structured(sections.experience, sections.education)


# Preserve the earlier version so a user can revisit it and a document can identify which
# profile it used.
@app.post("/api/profile")
def verify(p: Profile, db=DB):
    if not p.verified:
        raise HTTPException(422, "Verify profile first")
    if p.original:
        get(db, "file", p.original)
    add(db, "profile", p.model_dump())
    audit(db, "Master resume version verified")


@app.post("/api/settings")
def configure(s: Settings, db=DB):
    add(db, "settings", s.model_dump())
    audit(db, "Preferences changed")


class Credentials(Input):
    email: str
    key: str


# Write USAJOBS credentials to Windows Credential Manager. Activity entries describe the change
# without copying the secret.
@app.post("/api/credentials")
def credentials(c: Credentials, db=DB):
    if PREVIEW or os.name != "nt":
        raise HTTPException(403, "Set credentials in the Windows installation")
    try:
        keyring.set_password("JobForge", "usermail", c.email)
        keyring.set_password("JobForge", "usakey", c.key)
    except Exception:
        raise HTTPException(422, "Credential Manager unavailable")
    audit(db, "USAJOBS credentials updated")


@app.get("/api/providers")
def providers(db=DB):
    info = {}
    for name in KEYS:
        ready = False
        if os.name == "nt" and not PREVIEW:
            try:
                ready = bool(read_keys(name))
            except SourceError:
                pass
        info[name] = {**usage(db, name), "ready": ready}
    return info


class ApiKey(Input):
    key: str = Field(min_length=1, max_length=512)
    appId: str = Field("", max_length=256)


@app.post("/api/providers/{name}")
def save_provider(name: Literal["JSearch", "Adzuna"], data: ApiKey, db=DB):
    if PREVIEW or os.name != "nt":
        raise HTTPException(403, "Use the Windows installation")
    if name == "Adzuna" and not data.appId:
        raise HTTPException(422, "Enter the Adzuna app ID")
    try:
        for field, value in zip(KEYS[name], (data.key, data.appId)):
            keyring.set_password("JobForge", field, value)
    except Exception:
        raise HTTPException(422, "Credential Manager unavailable")
    audit(db, name + " credentials updated")


# A test uses the provider's real allowance. Keep its result separate from the normal search
# and its saved position.
@app.post("/api/providers/{name}/test")
def test_provider(name: Literal["JSearch", "Adzuna"], db=DB):
    if PREVIEW or os.name != "nt":
        raise HTTPException(403, "Use the Windows installation")
    try:
        jobs, _, _ = private_search(name, settings(db), "", "", test=True)
        message = f"Connected. {len(jobs)} readable postings before IT and duplicate checks."
        if name == "JSearch":
            message += " Test only checks one page (up to 10). Use Private Jobs → Refresh feeds to import multiple pages."
    except SourceError as exc:
        message = str(exc)
    audit(db, name + " · Test · " + message)
    return {"message": message}


@app.delete("/api/providers/{name}")
def remove_provider(name: Literal["JSearch", "Adzuna", "USAJOBS"], db=DB):
    if PREVIEW or os.name != "nt":
        raise HTTPException(403, "Use the Windows installation")
    for field in KEYS[name]:
        try:
            keyring.delete_password("JobForge", field)
        except keyring.errors.PasswordDeleteError:
            pass
        except Exception:
            raise HTTPException(422, "Credential Manager unavailable")
    audit(db, name + " credentials removed")


@app.get("/api/models")
def models():
    try:
        return ai.models()
    except Exception:
        raise HTTPException(503, "Ollama is offline. Local evidence matching remains available.")


@app.post("/api/models/install")
def install_model(model: Literal["qwen2.5:7b", "qwen2.5:3b"]):
    if PREVIEW or DEMO or os.name != "nt":
        raise HTTPException(403, "Use the installed Windows app.")
    try:
        ai.install(model)
    except Exception:
        raise HTTPException(
            503,
            "Download failed. Check Ollama, internet access and available disk space, then try again.",
        )
    return {"model": model}


# The lightweight polling endpoint returns a change marker. The date also changes at midnight
# when expiration labels may need refreshing.
def job_version(db):
    last = db.scalar(select(func.max(Record.id)).where(Record.kind == "activity"))
    return f"{date.today()}-{last or 0}-{catalog.current(db)}"


# Usage includes failed attempts and tests. Yield counts begin with this
# release, independent of subsequent cleanup or job status changes.
@app.get("/api/source-analytics")
def source_analytics(db=DB):
    from datetime import timedelta

    start = str(date.today() - timedelta(days=30))
    return dict(
        start=start,
        usage={name: usage(db, name) for name in ("JSearch", "Adzuna")},
        runs=[r.body for r in rows(db, "source_stats") if r.body["date"] >= start],
    )


@app.get("/api/catalog")
def catalog_changes(after: int = Query(ge=0), until: int = Query(ge=0), key: str = "", db=DB):
    return catalog.page(db, after, until, key)


@app.get("/api/latest-job")
def latest_job(version: bool = False, db=DB):
    if version:
        return job_version(db)
    row = rows(db, "job", 1).first()
    return row.id if row else 0


@app.get("/api/progress")
def progress():
    if ai.downloads["active"]:
        return dict(active=True, stage=ai.downloads["status"], waiting=0)
    return ai.progress


@app.get("/api/search/budget")
def search_budget(name: Literal["JSearch", "Adzuna"] = "JSearch", db=DB):
    return expanded.budget(db, settings(db), name)


@app.get("/api/search/next")
def next_search(
    keyword: str = "", location: str = Query("", max_length=150), nationwide: bool = False, db=DB
):
    s = settings(db)
    return {
        name: expanded.hint(s, keyword, location, nationwide, name)
        if s[name + "Expanded"]
        else plan_hint(name, query_plan(name, s, keyword, location, nationwide))
        for name in ("JSearch", "Adzuna")
        if s[name]
    }


# Validate the requested sector and geographic scope, then use the same discovery pipeline as
# scheduled refreshes.
@app.post("/api/search")
def search(
    keyword: str = "",
    sector: str = Query("", pattern="^(Federal|Private)?$"),
    location: str = Query("", max_length=150),
    series: str = Query("", pattern=r"^(\d{4}|all)?$"),
    nationwide: bool = False,
    restart: bool = False,
    db=DB,
):
    s = settings(db)
    if not s["boards"].strip() and not (s["JSearch"] or s["Adzuna"]) and sector != "Federal":
        raise HTTPException(422, "Add a public board in Job sources.")
    return discover(
        s,
        keyword,
        sector=sector,
        series=series,
        location=location,
        nationwide=nationwide,
        restart=restart,
    )


# The popup can verify a new key without importing a job, disclosing
# profile fields, or requiring Advanced assisted for an import-only user.
@app.get("/api/ext/status")
def extension_status(db=DB):
    return dict(
        paired=True,
        autofill=settings(db)["autonomy"] == "Advanced assisted",
        verified=bool(latest(db, "profile").get("verified")),
    )


# The paired add-on probes only a supported posting path before reading
# page text. Neither endpoint creates a job or returns profile information.
@app.post("/api/ext/description/check")
def check_description(page: posting_recovery.Page, db=DB):
    return {"needed": posting_recovery.target(db, page.url) is not None}


@app.post("/api/ext/description")
def capture_description(page: posting_recovery.Capture):
    return {"updated": posting_recovery.save(page, "Firefox")}


@app.post("/api/jobs/{id}/public-description")
def public_description(id: int):
    if PREVIEW or DEMO:
        raise HTTPException(409, "Use the desktop app for public checks.")
    return posting_recovery.check_public(id)


@app.post("/api/ext/open")
def open_posting(j: Job):
    with mutex, Session.begin() as db:
        row, created = ingest(db, j)
        return dict(id=row.id, created=created)


# Manual entry and a paired Firefox import share validation and duplicate detection. Keep these
# user-initiated records protected during cleanup.
@app.post("/api/ext/import")
@app.post("/api/jobs")
def create(j: Job):
    with mutex, Session.begin() as db:
        row, new = ingest(db, j)
        if not new:
            raise HTTPException(409, "This job is already in your workspace.")
        return row.id


# Serialize bulk changes with discovery so cleanup cannot remove a record while another thread
# is importing or enriching it.
def maintain(action, *args):
    if not search_lock.acquire(blocking=False):
        raise HTTPException(409, "Wait for the current job search to finish and try again.")
    try:
        with mutex, Session.begin() as db:
            db.connection().exec_driver_sql("BEGIN IMMEDIATE")
            return action(db, *args)
    finally:
        search_lock.release()


@app.post("/api/jobs/{id}/description")
def update_job_description(id: int, request: job_management.FullDescription):
    return maintain(job_management.replace_adzuna_description, id, request)


# Return only counts to the settings panel. Wake the background worker after
# maintain has committed the new preference and released its search lock.
@app.get("/api/job-management/descriptions")
def description_status(db=DB):
    return dict(**description_queue.summary(db), available=not (DEMO or PREVIEW))


@app.get("/api/job-management/description-issues")
def description_issues(state: str = "", reason: str = "", page: int = 1, db=DB):
    return description_queue.issues(db, state, reason, max(1, page))


# Groups are loaded on demand so polling queue counts never transfers long descriptions.
@app.get("/api/job-management/description-groups")
def description_groups(db=DB):
    return description_queue.review_groups(db)


@app.post("/api/job-management/description-groups")
def apply_descriptions(request: description_queue.Approval):
    return maintain(description_queue.approve, request)


# Register the concrete limit path before the generic queue controls.
@app.post("/api/job-management/descriptions/limit")
def description_limit(request: description_queue.CheckLimit):
    if DEMO or PREVIEW:
        raise HTTPException(409, "Employer checks require the desktop workspace.")
    result = maintain(description_queue.set_limit, request)
    description_queue.wake.set()
    return result


@app.post("/api/job-management/descriptions/{action}")
def description_control(
    action: Literal[
        "run",
        "pause",
        "resume",
        "retry",
        "local",
        "public",
        "adzuna_pages",
        "boards_enabled",
        "discover",
    ],
):
    if DEMO or PREVIEW:
        raise HTTPException(409, "Employer checks require the desktop workspace.")
    message = maintain(description_queue.control, action)
    description_queue.wake.set()
    return dict(message=message)


@app.post("/api/job-management/enrich")
def enrich_adzuna():
    return maintain(enrichment.enrich)


@app.post("/api/job-management/review")
def review_jobs(request: job_management.Review):
    return maintain(job_management.review, request)


@app.post("/api/job-management/cleanup")
def clean_expired(confirmation: expiration.Cleanup | None = None):
    return maintain(lambda db: expiration.cleanup(db, settings(db), confirmation))


@app.post("/api/job-management/preview")
def preview_reset():
    return maintain(job_management.reset)


@app.post("/api/job-management/reset")
def reset_jobs(request: job_management.Reset):
    return maintain(job_management.reset, request)


class SelectedJob(Input):
    id: int
    stamp: str
    status: str
    transitions: int


class StatusBatch(Input):
    jobs: list[SelectedJob] = Field(min_length=1)
    status: str


# A selection can span pages. Check the job identity and stage history under
# one write lock so a stale tab cannot overwrite a more recent transition.
@app.post("/api/job-status")
def update_statuses(batch: StatusBatch, db=DB):
    if batch.status not in STATUSES:
        raise HTTPException(422, "Choose a valid job status.")
    db.connection().exec_driver_sql("BEGIN IMMEDIATE")
    changed = 0
    seen = set()
    for item in batch.jobs:
        row = get(db, "job", item.id)
        job = row.body
        if (
            row.id in seen
            or row.stamp != item.stamp
            or job["status"] != item.status
            or len(job["history"]) != item.transitions
        ):
            raise HTTPException(409, "The selected jobs changed. Refresh and select them again.")
        seen.add(row.id)
        if item.status != batch.status:
            # Keep individual status history and applied snapshots, with one activity entry.
            change(db, row, status=batch.status, log_transition=False)
            changed += 1
    if changed:
        audit(db, f"Bulk status update · {changed} moved to {batch.status}")
    return {"changed": changed}


class Shortlist(Input):
    ids: list[int] = Field(min_length=1, max_length=50)


# Recheck the current database row before changing its status. A posting may have closed since
# the browser built the shortlist.
@app.post("/api/shortlist")
def shortlist(batch: Shortlist, db=DB):
    count = 0
    s = settings(db)
    for id in dict.fromkeys(batch.ids):
        row = get(db, "job", id)
        if not federal(row.body) or row.body["applied"] or row.body["status"] != "Discovered":
            continue
        if expiration.availability(row.body, row.stamp, s)["label"].startswith("Expired") or (
            row.body.get("deadline") and row.body["deadline"][:10] < date.today().isoformat()
        ):
            continue
        change(db, row, saved=True, status="Shortlisted")
        count += 1
    return count


# Keep a record of user changes so future extraction passes can distinguish a correction from
# an inferred value.
@app.post("/api/jobs/{id}/correct")
def correct(id: int, job: Job, db=DB):
    r = get(db, "job", id)
    new = job.model_dump()
    if any(same(new, other.body) for other in rows(db, "job") if other.id != id):
        raise HTTPException(409, "This would duplicate another job.")
    original = r.body.get("original") or {k: r.body.get(k, "") for k in new}
    manual = job_management.corrected(r.body)
    manual.update(k for k, v in new.items() if v != r.body.get(k, ""))
    if new["source"] == "Adzuna" and new["description"] != r.body.get("description"):
        new["enrichment"] = job_management.manual_origin(r.body)
        new["fullDescription"] = False
    r.body = {
        **r.body,
        **new,
        "original": original,
        "analysis": None,
        "manualFields": sorted(manual),
    }
    audit(db, "Job details reviewed")


# Build a package for one job. Both documents should tie back to the same verified profile,
# even if the editor has unsaved changes.
# Manual batches are durable, independent of the automatic daily limit.
@app.get("/api/preparation")
def preparation_status(db=DB):
    return preparation.status(db)


@app.post("/api/preparation")
def prepare_recommendations(selection: preparation.Selection):
    if DEMO or PREVIEW:
        raise HTTPException(409, "Background preparation requires the desktop app.")
    result = maintain(preparation.enqueue, selection)
    preparation.wake.set()
    return result


@app.post("/api/jobs/{id}/prepare")
def prepare(
    id: int,
    replace: bool = False,
    mode: Literal["Conservative", "Balanced", "Aggressive"] = "Balanced",
    db=DB,
):
    r = get(db, "job", id)
    version = rows(db, "profile", 1).first()
    if not version or not version.body.get("verified"):
        raise HTTPException(409, "Review and verify your master resume first.")
    config = settings(db)
    fed = federal(r.body)
    # Compose both from one verified version before writing either revision.
    drafts = []
    for kind in ("Federal resume" if fed else "Resume", "Cover letter"):
        if replace or kind not in r.body["drafts"]:
            opt = Options(
                kind=kind,
                mode=mode,
                tone=default_tone(config, fed) if kind == "Cover letter" else "Professional",
            )
            drafts.append(dict(compose(version.body, r.body, config, opt), profileId=version.id))
    for draft in drafts:
        save_draft(db, r, draft)
    if r.body["status"] in STATUSES[:3]:
        change(db, r, status="Ready for review")


class Update(Input):
    status: str | None = None
    saved: bool | None = None
    notes: str | None = None
    followup: str | None = None
    applied: str | None = None
    answers: list[int] | None = None


@app.post("/api/jobs/{id}")
def edit(id: int, u: Update, db=DB):
    r = get(db, "job", id)
    for val in [u.followup, u.applied]:
        if val:
            try:
                date.fromisoformat(val)
            except ValueError:
                raise HTTPException(422, "Choose a valid date")
    if u.answers is not None:
        change(db, r, answers=[get(db, "answer", x).public() for x in u.answers])
    change(db, r, **u.model_dump(exclude_none=True, exclude={"answers"}))
    if u.saved is not None and r.body["status"] in ["Discovered", "Shortlisted"]:
        change(db, r, status="Shortlisted" if u.saved else "Discovered")
    audit(db, "Application record updated")


@app.get("/api/jobs/{id}/matrix")
def federal_review(id: int, db=DB):
    return matrix(get(db, "job", id).body, latest(db, "profile"))


# Rank examples for the job detail panel. This writes an evidence preview independently of the
# percentage from jobs.match().
@app.post("/api/jobs/{id}/analyze")
def analyze(id: int, db=DB):
    r = get(db, "job", id)
    facts, _, method = ordered(profile(db), r.body, settings(db))
    r.body = dict(r.body, analysis=dict(evidence=facts[:5], method=method))
    audit(db, "Contextual evidence ranked")


@app.post("/api/jobs/{id}/generate")
def draft(id: int, opt: Options, retryOllama: bool = False, db=DB):
    generate(db, get(db, "job", id), opt, retry_ollama=retryOllama)


class Paragraph(Options):
    index: int = Field(ge=0, le=2)
    previous: str = Field(min_length=1, max_length=1500)


@app.post("/api/jobs/{id}/paragraph")
def suggest_paragraph(id: int, option: Paragraph, db=DB):
    # This route only proposes text. Approval, revisions and the original
    # letter remain unchanged until the user explicitly saves in Studio.
    row = get(db, "job", id)
    old = row.body.get("drafts", {}).get("Cover letter")
    version = rows(db, "profile", 1).first()
    config = settings(db)
    if (
        option.kind != "Cover letter"
        or not old
        or not version
        or old.get("profileId") != version.id
        or not config["model"]
    ):
        raise HTTPException(
            409,
            "Select a local model and generate a letter from your current verified profile first.",
        )
    config["paragraphRequest"] = dict(number=option.index + 1, text=option.previous)
    result = compose(profile(db), row.body, config, Options(kind="Cover letter", tone=option.tone))
    if not result["generated"]:
        raise HTTPException(
            409, result.get("writingIssue") or "No checked alternative was available."
        )
    replacement = result["text"].split("\n\n")[-4 + option.index]
    if replacement.strip() == option.previous.strip():
        raise HTTPException(409, "Ollama returned the same wording. Your draft is unchanged.")
    return dict(text=replacement, evidence=result["evidence"])


class Revision(Options):
    text: str = Field(min_length=1)
    approved: bool = False


# Save reviewed text as a new document version. Changes to the draft do not rewrite the master
# resume.
@app.post("/api/jobs/{id}/revision")
def revise(id: int, d: Revision, db=DB):
    r = get(db, "job", id)
    old = r.body["drafts"].get(d.kind)
    if not old:
        raise HTTPException(404, "Generate a draft first")
    save_draft(
        db,
        r,
        {
            **old,
            **d.model_dump(),
            "generatedAt": old.get("generatedAt") or old.get("updated"),
            "edited": old.get("edited") or d.text != old["text"],
        },
    )


@app.get("/api/documents")
def documents(db=DB):
    # The history list needs dates and job references only. Fetch text on demand.
    fields = ("job", "kind", "updated", "generatedAt", "approved")
    query = (
        select(Record.id, *(Record.body[field].label(field) for field in fields))
        .where(Record.kind == "revision")
        .order_by(Record.id.desc())
    )
    return [dict(row) for row in db.execute(query).mappings()]


@app.get("/api/documents/{id}")
def read_revision(id: int, db=DB):
    draft = get(db, "revision", id).body
    return {"text": draft["text"]}


class DocumentRemoval(Input):
    job: int
    kind: Literal["Resume", "Federal resume", "Cover letter"]
    updated: str = Field(min_length=1)
    revision: int | None = None


# Check the requested version against the current job before deletion. An old browser tab must
# not delete a newer replacement.
@app.delete("/api/documents")
def remove_document(item: DocumentRemoval | list[DocumentRemoval], db=DB):
    # Hold one transaction across all selections. A stale version or missing
    # job raises before commit, rolling back every deletion in this request.
    items = item if isinstance(item, list) else [item]
    if not items:
        raise HTTPException(422, "Select at least one document.")
    db.connection().exec_driver_sql("BEGIN IMMEDIATE")
    for selected in items:
        delete_version(db, selected)
    if isinstance(item, list):
        audit(db, f"Document History · {len(items)} documents removed")
    else:
        audit(db, item.kind + (" version removed" if item.revision else " draft removed"))
    return {"deleted": True}


def delete_version(db, item):
    # The Windows history also records the current save as a revision.
    # Delete its mirror in the same transaction so it cannot reappear.
    row = get(db, "job", item.job)
    drafts = dict(row.body["drafts"])
    current = drafts.get(item.kind)
    is_current = bool(current and current.get("updated") == item.updated)
    conflict = HTTPException(409, "This document changed. Reopen Document History and try again.")
    if item.revision is None:
        if not is_current:
            raise conflict
        del drafts[item.kind]
        # Deleting a draft must not cause the worker to recreate it.
        row.body = dict(row.body, drafts=drafts, holdAutomaticDrafts=True, prepareRequested=False)
        query = select(Record).where(
            Record.kind == "revision",
            Record.body["job"].as_integer() == item.job,
            Record.body["kind"].as_string() == item.kind,
            Record.body["updated"].as_string() == item.updated,
        )
        for revision in db.scalars(query):
            db.delete(revision)
    else:
        revision = get(db, "revision", item.revision)
        if is_current or any(
            revision.body.get(k) != getattr(item, k) for k in ("job", "kind", "updated")
        ):
            raise conflict
        db.delete(revision)


# Hand the saved document to export.py and send its bytes back as a download. The user chooses
# whether to upload it elsewhere.
@app.get("/api/jobs/{id}/export")
def output(id: int, kind: str, fmt: str, db=DB):
    d = get(db, "job", id).body["drafts"].get(kind)
    if not d:
        raise HTTPException(404, "No draft")
    return download(export(d, fmt), kind.replace(" ", "-") + "-" + str(id) + "." + fmt)


class Question(Input):
    question: str = Field(min_length=1, max_length=2000)
    answer: str = ""
    job: int | None = None


def require_advanced(db=DB):
    if settings(db)["autonomy"] != "Advanced assisted":
        raise HTTPException(403, "Enable Advanced assisted")


@app.post("/api/ext/propose", dependencies=[Depends(require_advanced)])
@app.post("/api/propose")
def propose(q: Question, db=DB):
    if screening.PRIVATE.search(q.question):
        return ""
    saved = next(
        (
            a.body["answer"]
            for a in rows(db, "answer")
            if a.body["question"].casefold() == q.question.casefold() and a.body.get("job") == q.job
        ),
        None,
    )
    return saved or answer(
        profile(db), get(db, "job", q.job).body if q.job else {}, q.question, settings(db)
    )


# Reuse an approved answer only when both job and question match. screening.draft decides
# whether a fresh answer is appropriate.
@app.post("/api/ext/screen", dependencies=[Depends(require_advanced)])
@app.post("/api/screen")
def screen(q: screening.Prompt, db=DB):
    j = get(db, "job", q.job).body if q.job else {}
    saved = next(
        (
            a.body["answer"]
            for a in rows(db, "answer")
            if a.body.get("job") == q.job and a.body["question"].casefold() == q.question.casefold()
        ),
        "",
    )
    return screening.draft(profile(db), j, settings(db), q, saved)


class Reviewed(screening.Prompt):
    answer: str = Field(min_length=1, max_length=50000)


class ReviewBatch(Input):
    items: list[Reviewed] = Field(min_length=1, max_length=30)


@app.post("/api/ext/review", dependencies=[Depends(require_advanced)])
@app.post("/api/review")
def review_answers(batch: ReviewBatch, db=DB):
    for item in batch.items:
        if item.job:
            get(db, "job", item.job)
        if screening.PRIVATE.search(item.question) or not item.fits(item.answer):
            raise HTTPException(422, "Review sensitive questions and length limits.")
    for item in batch.items:
        add(db, "answer", item.model_dump(include={"question", "job", "answer"}))
    audit(db, "Reviewed screening answers saved")
    return len(batch.items)


@app.get("/api/ext/jobs", dependencies=[Depends(require_advanced)])
def extension_jobs(db=DB):
    return [
        dict(
            id=r.id,
            title=r.body["title"],
            company=r.body["company"],
            documents=[kind for kind, d in r.body["drafts"].items() if d.get("approved")],
        )
        for r in rows(db, "job")
    ]


@app.get("/api/ext/document/{id}", dependencies=[Depends(require_advanced)])
def attachment(
    id: int,
    kind: Literal["Resume", "Federal resume", "Cover letter"],
    fmt: Literal["pdf", "docx"] = "pdf",
    db=DB,
):
    if not get(db, "job", id).body["drafts"].get(kind, {}).get("approved"):
        raise HTTPException(409, "Approve this document in JobForge first.")
    return output(id, kind, fmt, db)


@app.post("/api/ext/answers", dependencies=[Depends(require_advanced)])
@app.post("/api/answers")
def approve(q: Question, db=DB):
    if not q.answer:
        raise HTTPException(422, "Enter a reviewed answer.")
    if q.job:
        get(db, "job", q.job)
    add(db, "answer", q.model_dump())
    audit(db, "Screening answer approved")


@app.delete("/api/answers/{id}")
def remove(id: int, db=DB):
    db.delete(get(db, "answer", id))
    audit(db, "Screening answer removed")


# Reveal the new pairing token once. Replacing the stored digest invalidates the previous
# token, including on revocation.
@app.post("/api/pair")
def pair(revoke: bool = False, db=DB):
    if PREVIEW:
        raise HTTPException(403, "Pair from localhost on Windows.")
    token = secrets.token_urlsafe(32)
    db.execute(delete(Record).where(Record.kind == "pair"))
    if not revoke:
        add(db, "pair", {"hash": digest(token)})
    audit(db, "Firefox pairing revoked" if revoke else "Firefox pairing key created")
    return "" if revoke else token


# Expose only the fields needed by Firefox. Filter saved answers to the selected job and
# exclude sensitive questions.
@app.get("/api/ext/profile")
def ext_profile(job: int | None = None, db=DB):
    if settings(db)["autonomy"] != "Advanced assisted":
        raise HTTPException(403, "Enable Advanced assisted")
    p = profile(db)
    if job:
        get(db, "job", job)
    audit(db, "Firefox requested autofill suggestions")
    return dict(
        fields={
            k: p.get(k, "")
            for k in [
                "name",
                "email",
                "phone",
                "links",
                "location",
                "skills",
                "experience",
                "education",
                "certifications",
                "salary",
                "availability",
                "roles",
                "schools",
            ]
        },
        answers=[
            a.body
            for a in rows(db, "answer")
            if a.body.get("job") in (None, job) and not screening.PRIVATE.search(a.body["question"])
        ],
    )


# Build a portable archive of selected records and original files. A full offline database copy
# also preserves internal progress and usage records.
@app.get("/api/backup")
def backup(db=DB):
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
        for k in ["job", "profile", "answer", "settings", "revision", "activity", "file"]:
            records = list(rows(db, k))
            z.writestr(k + ".json", json.dumps([r.public() for r in records], ensure_ascii=False))
            if k == "file":
                for r in records:
                    z.writestr(f"originals/{r.id}." + r.body["name"].split(".")[-1], r.data)
    return download(out.getvalue(), "JobForge-backup.zip")


@app.delete("/api/data")
def erase(confirm: str, db=DB):
    if confirm != "DELETE":
        raise HTTPException(400, "Type DELETE")
    db.execute(delete(Record))
    clear_scores()
    if DEMO:
        add(db, "demo", {"seeded": True})
    with ai.lock:
        ai.cache.clear()
    if os.name == "nt":
        for k in sum(KEYS.values(), ()):
            try:
                keyring.delete_password("JobForge", k)
            except keyring.errors.PasswordDeleteError:
                pass
    audit(db, "Workspace cleared")


@app.get("/api/release")
def release():
    package = ROOT / "work" / "JobForge-Windows.zip"
    if not (PREVIEW and DEMO and package.is_file()):
        raise HTTPException(404, "Package unavailable")
    return FileResponse(package, filename=package.name)


if (ROOT / "web/dist").exists():
    app.mount("/", StaticFiles(directory=ROOT / "web/dist", html=True))
