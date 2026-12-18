# Store anonymous, cumulative job-source counts in one SQLite record. No
# posting text, API secrets, raw exceptions or tracking URLs belong here.
import time
from email.utils import parsedate_to_datetime

import httpx

from .db import add, rows

KEY = "enrichment_totals"
LOCAL = "Local cross-provider matching"
PUBLIC = "Adzuna public pages"
EMPLOYER = "Employer websites"
SOURCES = (PUBLIC, EMPLOYER, "Greenhouse", "Lever", "Ashby", "SmartRecruiters", LOCAL)


def record(db, sources, winner="", checks=1, successes=1):
    # Count each method at most once per job check. A redirect and subsequent
    # official board match count as two methods, with one successful source.
    if not sources or not checks:
        return
    if winner == LOCAL and successes:
        health(db, LOCAL, success=time.time())
    row = rows(db, KEY, 1).first()
    totals = dict(row.body) if row else {}
    for source in set(sources):
        if source not in SOURCES:
            continue
        old = totals.get(source, {})
        totals[source] = dict(
            checked=old.get("checked", 0) + checks,
            enriched=old.get("enriched", 0) + (successes if source == winner else 0),
        )
    if row:
        row.body = totals
    else:
        add(db, KEY, totals)


def health(db, host, **changes):
    # Keep one small, bounded health record keyed by fixed origins. No job
    # IDs, query strings or provider credentials are needed for the display.
    row = rows(db, "description_health", 1).first()
    data = dict(row.body) if row else {}
    data[host] = {**data.get(host, {}), **changes}
    if row:
        row.body = data
    else:
        add(db, "description_health", data)


def cooldown(response):
    # Retry-After can be a relative delay or an absolute HTTP date. Keep a
    # minimum one-hour domain cooldown for unavailable or throttled sources.
    value = response.headers.get("Retry-After", "").strip()
    try:
        seconds = (
            int(value)
            if value.isdecimal()
            else parsedate_to_datetime(value).timestamp() - time.time()
        )
        return max(3600, min(seconds, 253402300799 - time.time()))
    except (ValueError, OverflowError, TypeError, OSError):
        return 3600


class CoolingDown(ValueError):
    def __init__(self, remaining):
        self.remaining = remaining


class Restricted(ValueError):
    pass


def failure(exc):
    # Never persist exception strings. HTTP libraries may include an
    # authenticated request URL, and HTML or parsing errors can echo a page.
    if isinstance(exc, CoolingDown):
        return "deferred", "Source cooling down", exc.remaining
    if isinstance(exc, Restricted):
        return "restricted", "Site access rules prevent retrieval", 0
    if isinstance(exc, httpx.HTTPStatusError):
        code = exc.response.status_code
        prefix = f"HTTP {code} · "
        if code in (404, 410):
            return "missing", prefix + "Source page unavailable", 0
        if code in (401, 403, 451):
            return "restricted", prefix + "Access restricted", 0
        if code in (408, 425, 429) or code >= 500:
            return (
                "retry",
                prefix + ("Rate limited" if code == 429 else "Temporary provider failure"),
                cooldown(exc.response),
            )
        return "waitingSource", prefix + "Unsupported response", 0
    if isinstance(exc, httpx.TimeoutException):
        return "retry", "Connection timed out", 3600
    if isinstance(exc, httpx.HTTPError):
        return "retry", "Network failure", 3600
    return "waitingSource", "Unreadable or incomplete posting data", 0


def outcome(reason, options):
    if options or reason.startswith(
        ("Multiple", "Several", "Could not confirm", "The employer requisition")
    ):
        return "review", reason or "Multiple possible matches", 0
    return "waitingSource", reason or "No full description available", 0
