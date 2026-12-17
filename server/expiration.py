# Calculates availability independently from deletion. The label controls visibility while the
# due flag and protection checks control removal.
"""Local listing availability. A paginated search never proves absence."""

from datetime import date, datetime
from hashlib import sha256
from typing import Literal

from fastapi import HTTPException

from .db import audit, rows
from .job_management import corrected, removable
from .jobs import BOARD_NAMES
from .profile import Input

BOARDS = {"Greenhouse", "Lever", "Ashby", "SmartRecruiters"}


class Cleanup(Input):
    confirm: Literal["CLEAN"]
    token: str


def calendar(value):
    try:
        return date.fromisoformat(value[:10])
    except (ValueError, TypeError):
        return None


# Use a confirmed closing date or board removal when present. Otherwise estimate age from
# posting, import or a later board confirmation.
def availability(j, stamp, s, today=None):
    today = today or date.today()
    # Only structured or reviewed deadlines can trigger permanent cleanup.
    deadline = (
        calendar(j.get("deadline"))
        if (
            "deadline" in j.get("sourceFields", [])
            or "deadline" in corrected(j)
            or "sourceFields" not in j
            or j.get("manualEntry")
        )
        else None
    )
    gone = calendar(j.get("delistedOn"))
    grace = s["retentionDays"]
    if gone or deadline:
        closed = min(d for d in (gone, deadline) if d)
        if closed == gone or closed < today:
            reason = (
                "Missing from two complete board refreshes since "
                if closed == gone
                else "Closed on "
            ) + closed.isoformat()
            return dict(label="Expired", reason=reason, due=(today - closed).days >= grace)
        return dict(label="Active", reason="Closes on " + deadline.isoformat(), due=False)
    if j.get("boardMisses") == 1:
        return dict(
            label="Possibly expired",
            reason="Missing from one complete board refresh. Waiting for a second check.",
            due=False,
        )
    posted = calendar(j.get("posted"))
    seen = calendar(j.get("boardSeen"))
    try:
        imported = datetime.fromisoformat(stamp).astimezone().date()
    except (ValueError, TypeError):
        imported = None
    start = posted or imported or today
    basis = "posting" if posted else "import"
    # Older versions did not store board confirmations. Initial import is
    # evidence the opening was live then, even for long-running postings.
    if not seen and j.get("source") in BOARDS and j.get("requisition") and not j.get("manualEntry"):
        seen = imported
    if seen and seen >= start:
        start, basis = seen, "last confirmed on the board"
    age = max(0, (today - start).days)
    due = age > s["possibleDays"] + grace
    label = (
        "Expired (estimated)"
        if due
        else "Possibly expired"
        if age > s["possibleDays"]
        else "Active"
    )
    return dict(
        label=label, reason=f"{age} days since {basis}. No confirmed closing date.", due=due
    )


# Only complete inventories count as evidence of absence. A positive sighting clears prior
# misses even if the rest of the board failed.
def observe(records, line, ids, complete):
    """Scope each inventory to its exact provider and employer, including legacy jobs."""
    provider, _, slug = line.partition(" ")
    if provider not in BOARDS or not slug:
        return
    today = date.today().isoformat()
    for row in records:
        j = row.body
        if j["source"] != provider or j.get("manualEntry") or not j.get("requisition"):
            continue
        if "requisition" in corrected(j):
            continue
        if j.get("listingBoard"):
            if j["listingBoard"] != line:
                continue
        elif not (line in BOARD_NAMES and j["company"].casefold() == BOARD_NAMES[line].casefold()):
            # Legacy custom boards can be linked only by a positive ID and employer.
            if (
                j["requisition"] not in ids
                or j["company"].casefold() != slug.replace("-", " ").casefold()
            ):
                continue
        if j["requisition"] in ids:
            change = dict(boardSeen=today, boardMisses=0, delistedOn="")
        elif complete and not j.get("delistedOn"):
            misses = min(2, j.get("boardMisses", 0) + 1)
            change = dict(boardMisses=misses, delistedOn=today if misses == 2 else "")
        else:
            continue
        row.body = dict(j, listingBoard=line, **change)


# Accept a new provider deadline for the same posting while respecting a deadline the user
# corrected.
def refresh_dates(row, incoming):
    j = row.body
    source = j["source"].split(" · ")[0]
    if (
        source not in {"USAJOBS", "JSearch", "Adzuna"}
        or incoming.source.split(" · ")[0] != source
        or j.get("manualEntry")
        or not (
            (incoming.requisition and incoming.requisition == j["requisition"])
            or (incoming.url and incoming.url == j["url"])
        )
    ):
        return
    updates = {
        k: getattr(incoming, k)
        for k in ("deadline", "posted")
        if k in incoming._provided and k not in corrected(j) and calendar(getattr(incoming, k))
    }
    if updates:
        if "sourceFields" in j:
            updates["sourceFields"] = sorted(set(j["sourceFields"]).union(updates))
        row.body = {**j, **updates}


# Use the same candidate calculation for preview and execution. Automatic runs also respect the
# opt-out and never reset search cursors.
def cleanup(db, s, confirmation=None, *, automatic=False, today=None):
    if automatic and not s["autoCleanup"]:
        return
    today = today or date.today()
    candidates = []
    protected = 0
    due = [row for row in rows(db, "job") if availability(row.body, row.stamp, s, today)["due"]]
    if due:
        safe = {row.id for row in removable(db, due)}
        for row in due:
            if row.id in safe:
                candidates.append(row)
            else:
                protected += 1
    token = sha256(repr([(r.id, r.stamp) for r in candidates]).encode()).hexdigest()
    if not automatic and confirmation is None:
        return dict(remove=len(candidates), protected=protected, token=token)
    if not automatic and token != confirmation.token:
        raise HTTPException(409, "Your job list changed. Preview cleanup again.")
    for row in candidates:
        db.delete(row)
    message = f"Expired jobs · {len(candidates)} removed · {protected} protected"
    if candidates or not automatic:
        audit(db, message)
    return dict(removed=len(candidates), protected=protected, message=message)
