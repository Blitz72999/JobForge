# Manages JSearch requests. The usage ledger answers how much can be spent, while a
# separate search record answers where to resume.
"""Opt-in, metered job searches. Credentials never enter the record store."""

import hashlib
import json
import re
from datetime import date, timedelta
from threading import Lock
from urllib.parse import unquote_plus, urlsplit

import httpx
import keyring
from sqlalchemy import select

from .db import Record, Session, add, latest
from .feeds import IncompleteSearch, complete_text
from .jobs import STATE_NAMES, Job

KEYS = {
    "JSearch": ("jsearch_key",),
    "USAJOBS": ("usakey", "usermail"),
}
# Search v2 matches publisher names. Check official application links as
# well when a syndication partner still delivers a federal announcement.
EXCLUDED_PUBLISHERS = "USAJobs,USAJOBS,USA Jobs,USAJOBS.gov"
lock = Lock()


class SourceError(Exception):
    # Expanded searches use structured metadata for retry decisions. Only the
    # sanitized message is ever passed to the activity log or browser.
    def __init__(self, message, *, code=None, transient=False):
        super().__init__(message)
        self.code = code
        self.transient = transient or code in (408, 500, 502, 503, 504)


# Look up the keys only when needed. The UI can show whether a provider is configured without
# receiving the actual values.
def credentials(name):
    try:
        values = [keyring.get_password("JobForge", k) for k in KEYS[name]]
    except Exception:
        raise SourceError("Credential Manager unavailable") from None
    if not all(values):
        raise SourceError("Save credentials in Job Source Settings")
    return values


def counts(db, name):
    today = date.today()
    earliest = (today - timedelta(days=30)).isoformat()
    return {
        d: n for d, n in latest(db, "usage_" + name).items() if earliest <= d <= today.isoformat()
    }


def usage(db, name):
    history = counts(db, name)
    return dict(today=history.get(date.today().isoformat(), 0), period=sum(history.values()))


# Record allowance before sending traffic. A failed response may still count against the
# provider's quota.
def reserve(name, s, requested=1):
    # Persist before transmission, including failures that might be billable.
    with lock, Session.begin() as db:
        history = counts(db, name)
        day = date.today().isoformat()
        if history.get(day, 0) >= s[name + "Daily"]:
            raise SourceError("Daily request limit reached")
        if sum(history.values()) >= s[name + "Period"]:
            raise SourceError("31-day request limit reached")
        units = min(
            requested,
            s[name + "Daily"] - history.get(day, 0),
            s[name + "Period"] - sum(history.values()),
        )
        history[day] = history.get(day, 0) + units
        add(db, "usage_" + name, history)
        return units


# Key the cursor by provider, query and place. Recent results can restart on a new day without
# discarding progress through older pages.
def query_plan(name, s, keyword, location, nationwide=False, restart=False):
    """Keep separate positions per provider, search and geographical scope."""
    term = keyword.strip() or s["apiQuery"]
    home = STATE_NAMES.get(s["homeState"], "")
    place = "" if nationwide else (location.strip() or home or s["apiLocation"])
    automatic = bool(home and not location.strip() and not nationwide)
    size = 0  # Retain the original JSearch cursor identity across the upgrade.
    daily = s[name + "RecentFirst"]
    day = date.today().isoformat()
    with Session() as db:
        while True:
            # A cursor belongs to the exact upstream query. An older unfiltered
            # cursor must not bring back summaries or pause the new search.
            scope = [name, term.casefold(), place.casefold(), size]
            if name == "JSearch":
                scope.append(EXCLUDED_PUBLISHERS)
            identity = json.dumps(scope)
            key = "search_" + hashlib.sha256(identity.encode()).hexdigest()
            progress = {} if restart else latest(db, key)
            saved = latest(db, key + "_today") if daily and not restart else {}
            recent = saved if saved.get("day") == day else {}
            # A history reserve can finish local history ahead of today's results.
            if automatic and place and progress.get("done") and not recent.get("cursor"):
                place = ""
                continue
            break
        plan = dict(key=key, term=term, place=place, local=automatic and bool(place), **progress)
        if daily:
            plan["recent"] = dict(key=key + "_today", term=term, place=place, **recent)
            plan["recent"]["day"] = day
            plan["restart"] = restart
    return plan


def plan_hint(name, plan):
    label = plan["place"] or "United States"
    if "recent" in plan:
        recent = plan["recent"]

        def status(scope, complete, initial):
            if scope.get("paused"):
                return "paused"
            if scope.get("done"):
                return complete
            return "continue" if scope.get("cursor") else initial

        today = status(recent, "checked", "new search")
        history = status(plan, "complete", "first batch")
        interval = "Today"
        return f"{label} · {interval} {today} · History {history}"
    if plan.get("paused"):
        return f"{label} · continuation paused. Restart this search or choose another scope."
    if plan.get("done"):
        return f"{label} · end of results. Restart to check for new listings."
    return f"{label} · " + ("next batch" if plan.get("cursor") else "first batch")


# Persist the pending position in the caller's transaction so a failed import can be retried
# from its earlier position.
def save_progress(db, plan):
    if "recent" in plan:
        save_progress(db, plan["recent"])
    if "pending" not in plan:
        return
    # Commit the continuation in the same transaction as the corresponding jobs.
    record = db.scalar(select(Record).where(Record.kind == plan["key"]))
    if record:
        record.body = plan["pending"]
    else:
        add(db, plan["key"], plan["pending"])


# Collect a bounded set of pages. Track repeated responses and stop when the provider signals
# exhaustion or the available budget runs out.
def private_search(name, s, keyword, location, *, test=False, plan=None):
    """Connection tests never consume or replace a saved search position."""
    single = test or s["singleApiRequest"]
    limit = 1 if single else s[name + "Pages"]
    requested = s["JSearchPages"] if single and not test else 1
    jobs = []
    seen = set()
    plan = plan if plan is not None else query_plan(name, s, keyword, location, restart=True)
    cursor = plan.get("cursor", "")
    # Detect cycles across scheduled runs without keeping old provider tokens.
    fingerprints = list(plan.get("fingerprints", []))
    cursors = list(plan.get("cursor_hashes", []))
    values = credentials(name)
    for step in range(1, limit + 1):
        page = plan.get("page", 1) + step - 1
        try:
            units = reserve(name, s, requested)
            plan["reserved"] = units
            batch, next_cursor, more = private_page(
                name,
                s,
                plan["term"],
                plan["place"],
                values,
                page,
                cursor,
                units,
                today="day" in plan,
                metrics=plan,
            )
        except SourceError as exc:
            if cursor and exc.code in (400, 410, 422):
                plan["pending"] = {"paused": True}
                raise IncompleteSearch(
                    jobs, "Saved cursor rejected. Search paused. Restart to request fresh results."
                ) from exc
            if step == 1:
                raise
            raise IncompleteSearch(jobs, f"Stopped before completing page {page}. {exc}") from exc
        ids = sorted({job.requisition or job.url for job in batch})
        fingerprint = hashlib.sha256(json.dumps(ids).encode()).hexdigest() if ids else ""
        before = len(jobs)
        for job in batch:
            key = job.requisition or job.url
            if key not in seen:
                jobs.append(job)
                seen.add(key)
        if (batch and len(jobs) == before) or (fingerprint and fingerprint in fingerprints):
            plan["pending"] = {"paused": True}
            raise IncompleteSearch(jobs, f"Repeated listings on page {page}. Pagination stopped.")
        token_hash = hashlib.sha256(next_cursor.encode()).hexdigest() if next_cursor else ""
        if more and token_hash and token_hash in cursors:
            plan["pending"] = {"paused": True}
            raise IncompleteSearch(jobs, f"Repeated cursor on page {page}. Pagination stopped.")
        cursor = next_cursor
        if token_hash:
            cursors.append(token_hash)
        if fingerprint:
            fingerprints.append(fingerprint)
        plan["pending"] = dict(
            page=page + 1,
            cursor=cursor,
            cursor_hashes=cursors[-64:],
            fingerprints=fingerprints[-64:],
            done=not more,
        )
        if not more:
            break
    return jobs, units if single else step, more


def available(plan):
    return not (plan.get("paused") or plan.get("done"))


# Split today's allowance between fresh listings and older results. Each pass carries its own
# continuation state.
def recent_first(s, plan, name="JSearch"):
    """Split a refresh between recent postings and all-dates history."""
    with Session() as db:
        used = usage(db, name)
    remaining = min(
        s[name + "Pages"], s[name + "Daily"] - used["today"], s[name + "Period"] - used["period"]
    )
    recent = plan["recent"]
    if not available(recent) and not available(plan):
        return []
    if remaining <= 0:
        raise SourceError(
            "Daily request limit reached"
            if used["today"] >= s[name + "Daily"]
            else "31-day request limit reached"
        )
    floor = min(s[name + "HistoryReserve"], remaining) if available(plan) else 0
    jobs = {}
    for scope, holdback in [(recent, floor), (plan, 0)]:
        if not available(scope) or remaining <= holdback:
            continue
        is_today = scope is recent
        while remaining > holdback:
            pages = min(5, remaining - holdback) if is_today else remaining
            options = {**s, "singleApiRequest": True, name + "Pages": pages}
            # Use the same pagination and loop checks for each request, including
            # the cursor just returned within this refresh.
            step = {**scope, **scope.get("pending", {})}
            for key in ("reserved", "pending", "recent"):
                step.pop(key, None)
            try:
                batch, _, more = private_search(name, options, "", "", plan=step)
            except (SourceError, IncompleteSearch) as error:
                for job in getattr(error, "jobs", []):
                    jobs.setdefault(job.requisition or job.url, job)
                if not jobs and "reserved" not in step:
                    raise
                label = "Today" if is_today else "History"
                raise IncompleteSearch(list(jobs.values()), f"{label} · {error}") from error
            finally:
                if "reserved" in step:
                    remaining -= step["reserved"]
                    scope["spent"] = scope.get("spent", 0) + step["reserved"]
                    scope["calls"] = scope.get("calls", 0) + 1
                if "pending" in step:
                    scope["pending"] = step["pending"]
                    if is_today:
                        scope["pending"]["day"] = recent["day"]
            if is_today and plan["restart"]:
                # Only reset history once the requested restart has actually succeeded.
                plan["pending"] = {}
            for job in batch:
                jobs.setdefault(job.requisition or job.url, job)
            if not is_today or not more or step["reserved"] < pages:
                break
    return list(jobs.values())


def batch_report(plan, name="JSearch"):
    recent = plan["recent"]
    calls = recent.get("calls", 0) + plan.get("calls", 0)
    label = plan["place"] or "United States"
    message = f"{label} · {calls} request{'s' if calls != 1 else ''} · credits reserved for today’s jobs {recent.get('spent', 0)}, history {plan.get('spent', 0)}"
    for title, scope in (("Today", recent), ("History", plan)):
        progress = scope.get("pending", scope)
        if progress.get("paused"):
            message += f" · {title} paused"
        elif progress.get("done"):
            message += f" · {title} complete"
        elif progress.get("cursor") or progress.get("page"):
            message += f" · {title} has more"
    if (
        plan["local"]
        and plan.get("pending", plan).get("done")
        and not recent.get("pending", recent).get("cursor")
    ):
        message += " · US next"
    return message


# Only this fixed JSearch endpoint can receive a private search key. Never log the
# authenticated URL cannot leak into the activity log.
def private_page(
    name, s, keyword, location, values, page, cursor, units, *, today=False, metrics=None
):
    term = keyword
    city = location
    headers = {"Accept": "application/json"}
    if name != "JSearch":
        raise SourceError("Unsupported search provider")
    url = "https://api.openwebninja.com/jsearch/search-v2"
    params = {
        "query": term
        + " in "
        + (city + ", United States" if city in STATE_NAMES.values() else city or "United States"),
        "num_pages": units,
        "exclude_job_publishers": EXCLUDED_PUBLISHERS,
    }
    if today:
        params["date_posted"] = "today"
    if cursor:
        params["cursor"] = cursor
    headers["x-api-key"] = values[0]
    try:
        res = httpx.get(
            url,
            params=params,
            headers=headers,
            timeout=120 if units > 1 else 45,
            follow_redirects=False,
        )
    except httpx.TimeoutException:
        raise SourceError(
            "Request timed out. Retry later or narrow the search.", transient=True
        ) from None
    except (httpx.ReadError, httpx.WriteError, httpx.RemoteProtocolError):
        raise SourceError("Connection interrupted.", transient=True) from None
    except httpx.HTTPError:
        raise SourceError("Connection failed. Check network, proxy and TLS settings.") from None
    code = res.status_code
    if not 200 <= code < 300:
        hint = {
            400: "Check the keyword and location.",
            401: "Check the stored credentials.",
            403: "Check access to the API and your plan.",
            404: "Search endpoint unavailable.",
            422: "Check the keyword and location.",
            429: "Provider quota or rate limit reached.",
        }.get(
            code,
            "Provider unavailable. Retry later."
            if code >= 500
            else "Unexpected provider response.",
        )
        if name == "JSearch" and code in (401, 403):
            hint += " Use an OpenWeb Ninja key, not a RapidAPI key."
        raise SourceError(f"HTTP {code} · {hint}", code=code)
    try:
        data = res.json()
    except ValueError:
        raise SourceError(
            f"HTTP {code} · Expected JSON. Check for a proxy or provider outage."
        ) from None
    if isinstance(data, dict):
        if str(data.get("status", "OK")).upper() not in {"OK", "SUCCESS", "200"} or data.get(
            "error"
        ):
            raise SourceError(
                f"HTTP {code} · Provider reported an error. Check usage and plan in the provider dashboard."
            )
        records = data.get("data", data.get("jobs", data.get("results")))
        if isinstance(records, dict):
            records = records.get("jobs", records.get("results"))
    else:
        records = data
    if not isinstance(records, list):
        raise SourceError(f"HTTP {code} · Unexpected response format. Missing listings array.")
    # Count raw provider rows before conversion and deduplication. Keep these
    # diagnostics outside pending so no response payload enters saved cursors.
    if name == "JSearch" and metrics is not None:
        metrics["returned"] = len(records)
    jobs = []
    unsafe = 0
    excluded = 0
    for row in records:
        try:
            job = convert(name, row)
            # Filter retired publishers after JSearch returns its page, so
            # the request identity and existing continuation tokens survive.
            domain = (urlsplit(job.url).hostname or "").lower().rstrip(".")
            if (
                job.sector == "Federal"
                or job.source.casefold() in {"jsearch · adzuna", "jsearch · adzuna.com"}
                or domain == "adzuna.com"
                or domain.endswith(".adzuna.com")
            ):
                # Do not treat an excluded-only page as a malformed response.
                # Its cursor and raw credit accounting still belong to this query.
                excluded += 1
                continue
            text = unquote_plus(job.model_dump_json())
            if any(v in text for v in values if len(v) > 6):
                unsafe += 1
                continue
            if job.url:
                jobs.append(job)
        except (ValueError, TypeError, KeyError, AttributeError, IndexError):
            continue
    if records and not jobs and not excluded:
        raise SourceError(
            f"Received {len(records)} listings. {unsafe} blocked for exposed credentials, {len(records) - unsafe} missing required details or valid links."
        )
    info = data if isinstance(data, dict) else {}
    # Only pass opaque tokens to the same fixed API host. Empty pages may still advance.
    # The documented continuation is data.cursor. An echoed top-level
    # cursor must not override a nested continuation or an explicit end.
    nested = info.get("data")
    if isinstance(nested, dict) and ("cursor" in nested or "next_cursor" in nested):
        token = nested.get("next_cursor") or nested.get("cursor")
        if isinstance(token, str) and token.strip():
            return jobs, token, True
        return jobs, "", False
    for part in (info, info.get("pagination"), info.get("meta")):
        if isinstance(part, dict):
            token = part.get("next_cursor") or part.get("cursor")
            if isinstance(token, str) and token.strip():
                return jobs, token, True
    return jobs, "", False


# Normalize a JSearch listing, combining the summary and any extra sections.
def convert(name, r):
    def pay(low, high):
        return " – ".join("$" + str(n) for n in (low, high) if n)

    link = (
        r.get("job_apply_link")
        or next(
            (
                o["apply_link"]
                for o in r.get("apply_options") or []
                if isinstance(o, dict) and o.get("apply_link")
            ),
            None,
        )
        or r.get("job_google_link")
    )
    publisher = (r.get("job_publisher") or "").strip()[:80]
    # Mark federal results for exclusion by private_page, including
    # official links hidden among an aggregator's alternate apply options.
    links = [
        link,
        *(o.get("apply_link") for o in r.get("apply_options") or [] if isinstance(o, dict)),
    ]
    federal = bool(re.fullmatch(r"usa\s*jobs(?:\.gov)?", publisher, re.I))
    for candidate in links:
        if isinstance(candidate, str) and re.match(
            r"^https?://(?:[\w-]+\.)*usajobs\.gov(?::443)?(?:[/?#]|$)", candidate, re.I
        ):
            federal = True
            link = candidate
            break
    highlights = r.get("job_highlights") or {}
    highlights = (
        {k.casefold(): v for k, v in highlights.items()} if isinstance(highlights, dict) else {}
    )
    sections = [
        (name, highlights.get(name.lower()))
        for name in (
            "Responsibilities",
            "Qualifications",
            "Requirements",
            "Skills",
            "Preferred qualifications",
            "Benefits",
        )
    ]
    required = complete_text("", sections[1:3])

    salary = pay(r.get("job_min_salary"), r.get("job_max_salary"))
    job = Job(
        title=r["job_title"],
        company=r["employer_name"],
        sector="Federal" if federal else "Private",
        source=name + (" · " + publisher if publisher else ""),
        salary=r.get("job_salary_string")
        or ((salary + " " + (r.get("job_salary_period") or "")).strip() if salary else ""),
        location=", ".join(x for x in [r.get("job_city"), r.get("job_state")] if x)
        or r.get("job_location")
        or r.get("job_country")
        or "",
        country=r.get("job_country") or "",
        description=complete_text(r.get("job_description"), sections),
        required=required,
        mode="Remote" if r.get("job_is_remote") else "",
        employment=r.get("job_employment_type") or "",
        posted=(r.get("job_posted_at_datetime_utc") or "")[:10],
        deadline=(r.get("job_offer_expiration_datetime_utc") or "")[:10],
        url=link,
        requisition=str(r["job_id"]) if r.get("job_id") is not None else "",
    )
    return job
