# Handles bulk re-evaluation and removal. The protection rules here are also used by automatic
# expiration.
"""Local maintenance for imported postings. No feed requests or credit changes."""

from hashlib import sha256
from typing import Literal

from fastapi import HTTPException
from pydantic import Field
from sqlalchemy import delete, select, update

from .db import Record, audit, get, rows
from .jobs import Job
from .legacy_fields import HOURS, TYPE
from .profile import Input

FEEDS = {"JSearch", "USAJOBS", "Greenhouse", "Lever", "Ashby", "SmartRecruiters"}
SUGGESTED = ("category", "level", "appointment", "relocation", "telework", "travel")
DERIVED = SUGGESTED + (
    "skills",
    "experience",
    "education",
    "preferred",
    "required",
    "specialized",
    "eligibility",
    "clearance",
    "citizenship",
    "assessment",
    "documents",
    "substitution",
    "grade",
    "series",
    "employment",
    "schedule",
    "mode",
    "salary",
    "deadline",
)


class Review(Input):
    mode: Literal["missing", "all"]
    # Group identical display classifications so large imports need only a list of IDs.
    suggestions: dict[
        Literal["category", "level", "appointment", "relocation", "telework", "travel"],
        dict[str, list[int]],
    ] = Field(default_factory=dict)


class Reset(Input):
    confirm: Literal["RESET"]
    token: str


def missing(value):
    return (value or "").strip().casefold() in {
        "",
        "n/a",
        "na",
        "unknown",
        "unlisted",
        "not listed",
    }


# For older jobs without a recorded field list, compare current values with the original
# snapshot to recover manual edits.
def corrected(j):
    if "manualFields" in j:
        return set(j["manualFields"])
    return {k for k, v in j.get("original", {}).items() if v != j.get(k)}


def protected(j):
    keys = corrected(j)
    if "sourceFields" in j:
        # USAJOBS can supply travel in a separate lookup after validation.
        if j["source"] == "USAJOBS":
            keys.add("travel")
        return keys.union(j["sourceFields"])
    # Old records did not distinguish structured feed data from extracted text.
    source = j["source"].split(" · ")[0]
    if source == "USAJOBS":
        keys.update(
            (
                "appointment",
                "travel",
                "telework",
                "relocation",
                "grade",
                "series",
                "documents",
                "eligibility",
                "specialized",
            )
        )
    if source in {"JSearch", "SmartRecruiters"}:
        keys.add("required")
    keys.update(("salary", "employment", "schedule", "mode", "deadline"))
    return keys


def reparse(j, description):
    """Replace inferred fields while keeping explicit corrections and feed metadata."""
    locked = protected(j)
    keep = {k: j[k] for k in Job.model_fields if k in j and (k not in DERIVED or k in locked)}
    keep["description"] = description
    parsed = Job(**keep).model_dump()
    updated = {k: parsed[k] for k in DERIVED if k not in locked}
    return dict(**updated, description=description, analysis=None)


def manual_origin(j):
    return {"excerpt": j.get("enrichment", {}).get("excerpt", j["description"])}


# Rebuild eligible fields through Job validation. The selected mode controls whether populated
# inferred fields can change.
def review(db, request):
    by_job = {}
    for field, groups in request.suggestions.items():
        for value, ids in groups.items():
            if not missing(value) and len(value) <= 100:
                for job_id in ids:
                    by_job.setdefault(job_id, {})[field] = value
    changed = total = skipped = 0
    for row in rows(db, "job"):
        j = row.body
        total += 1
        manual = corrected(j)
        locked = protected(j)
        refresh = {
            k
            for k in DERIVED
            if k not in manual
            and (missing(j.get(k)) or (request.mode == "all" and k not in locked))
        }
        if j["source"] == "Adzuna" and request.mode == "all" and "schedule" not in manual:
            if HOURS.search(j.get("schedule", "")) and TYPE.search(j["schedule"]):
                refresh.add("schedule")
        if not refresh:
            continue
        values = {k: j[k] for k in Job.model_fields if k in j and k not in refresh}
        try:
            found = Job(**values).model_dump()
        except ValueError:
            # A malformed legacy posting must not abort the entire workspace.
            skipped += 1
            continue
        found.update(by_job.get(row.id, {}))
        updates = {
            k: found[k]
            for k in refresh
            if not missing(found[k]) and found[k].casefold() != j.get(k, "").casefold()
        }
        if updates:
            # Snapshot user edits before automatic changes so a second pass stays idempotent.
            row.body = dict(j, **updates, manualFields=sorted(manual), analysis=None)
            changed += 1
    label = "missing fields" if request.mode == "missing" else "all fields"
    message = f"Re-evaluated {label} · {total} jobs checked · {changed} updated · {skipped} skipped"
    audit(db, message)
    return dict(total=total, changed=changed, skipped=skipped, message=message)


def restore_legacy(db):
    restored = db.execute(update(Record).where(Record.kind == "retired_adzuna").values(kind="job"))
    message = f"Restored {restored.rowcount} archived listings. Searches remain disabled."
    audit(db, message)
    return {"message": message}


# Check both the job and separately stored answers or revisions. A job with no visible draft
# can still contain work worth keeping.
def removable(db, records):
    linked = set(
        db.scalars(
            select(Record.body["job"].as_integer()).where(Record.kind.in_(("revision", "answer")))
        )
    )
    # Legacy individual imports could be identified by a feed URL. Their audit
    # record was written immediately after the job in the same transaction.
    linked.update(
        db.scalars(
            select(Record.id - 1).where(
                Record.kind == "activity",
                Record.body["message"].as_string() == "Individual posting added",
            )
        )
    )
    for row in records:
        job = row.body
        source = job["source"].split(" · ")[0]
        # Retained and deliberately restored legacy listings can no longer
        # be fetched again. Do not silently purge them on launch.
        if source == "Adzuna":
            continue
        legacy_import = source in FEEDS and (job.get("requisition") or source == "JSearch")
        imported = not job.get("manualEntry", not legacy_import)
        if (
            imported
            and row.id not in linked
            and job.get("status") == "Discovered"
            and not any(
                job.get(k)
                for k in (
                    "saved",
                    "drafts",
                    # A pending user-requested package is intentional work.
                    "prepareRequested",
                    "answers",
                    "applied",
                    "submitted",
                    "followup",
                    "notes",
                    "history",
                    "original",
                    "manualFields",
                )
            )
        ):
            yield row


# Show a preview before deletion. A changed candidate list invalidates the confirmation, and
# usage history survives the reset.
def reset(db, confirmation=None):
    records = list(rows(db, "job"))
    remove = list(removable(db, records))
    kept = len(records) - len(remove)
    token = sha256(repr([(r.id, r.stamp) for r in remove]).encode()).hexdigest()
    if confirmation is None:
        return dict(remove=len(remove), kept=kept, token=token)
    if confirmation.token != token:
        raise HTTPException(409, "Your job list changed. Preview the reset again.")
    for row in remove:
        db.delete(row)
    db.execute(delete(Record).where(Record.kind.startswith("search_", autoescape=True)))
    message = f"Reset search progress · {len(remove)} jobs removed · {kept} kept"
    audit(db, message)
    return dict(removed=len(remove), kept=kept, message=message)


class DeleteListing(Input):
    confirm: Literal["DELETE"]
    token: str


def delete_listing(db, id, confirmation=None):
    # Only the explicit detail action may override automatic cleanup protections.
    # Bind confirmation to the current job and its separate history records so a
    # background draft or a newly saved answer forces a fresh review.
    job = get(db, "job", id)
    linked = list(
        db.scalars(
            select(Record)
            .where(
                Record.kind.in_(("revision", "answer")),
                Record.body["job"].as_integer() == id,
            )
            .order_by(Record.id)
        )
    )
    token = sha256(repr([r.public() for r in [job, *linked]]).encode()).hexdigest()
    if confirmation is None:
        return dict(
            token=token,
            title=job.body["title"],
            company=job.body.get("company"),
            status=job.body.get("status"),
            drafts=len(job.body.get("drafts", {})),
            revisions=sum(r.kind == "revision" for r in linked),
            answers=sum(r.kind == "answer" for r in linked),
            notes=bool(job.body.get("notes")),
        )
    if confirmation.token != token:
        raise HTTPException(409, "Listing changed. Review deletion again.")
    # Job-specific answers must never become global Firefox autofill suggestions.
    # Shared answers and snapshots attached to other jobs remain intact.
    for row in linked:
        db.delete(row)
    db.delete(job)
    audit(db, "Job listing deleted")
    return {"deleted": id}
