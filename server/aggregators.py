# Manages JSearch and Adzuna requests. The usage ledger answers how much can be spent, while a
# separate search record answers where to resume.
"""Opt-in, metered job searches. Credentials never enter the record store."""

import hashlib
import json
import re
from datetime import UTC, date, datetime, timedelta
from threading import Lock
from urllib.parse import unquote_plus, urlsplit

import httpx
import keyring
from sqlalchemy import func, select

from . import adzuna_fields
from .db import Record, Session, add, latest
from .feeds import IncompleteSearch, complete_text, plain
from .jobs import STATE_NAMES, Job

KEYS = {
    "JSearch": ("jsearch_key",),
    "Adzuna": ("adzuna_key", "adzuna_id"),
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


def week_usage(history):
    start = (date.today() - timedelta(days=6)).isoformat()
    return sum(n for day, n in history.items() if day >= start)


def trial_usage(db):
    # Each Adzuna reservation has always created one record per call. Count
    # even expired reservations, since the activation trial does not renew.
    return db.scalar(select(func.count()).where(Record.kind == "usage_Adzuna"))


# Apply overlapping trial, week and minute limits. A daily budget alone cannot prevent shorter
# bursts from exceeding the plan.
def check_adzuna(db, s, history):
    if s["AdzunaPlan"] == "Free" and trial_usage(db) >= 25:
        raise SourceError("Adzuna trial limit reached (25 total calls)")
    if week_usage(history) >= s["AdzunaWeek"]:
        raise SourceError("7-day request limit reached")
    # Check the timestamp of the Nth last call, including tests and other
    # refreshes, so restarting the app cannot reset a minute's allowance.
    limit = s["AdzunaMinute"]
    if not limit:
        raise SourceError("Adzuna requests paused")
    oldest = db.scalar(
        select(Record.stamp)
        .where(Record.kind == "usage_Adzuna")
        .order_by(Record.id.desc())
        .offset(limit - 1)
        .limit(1)
    )
    if oldest and datetime.fromisoformat(oldest) > datetime.now(UTC) - timedelta(minutes=1):
        raise SourceError("Adzuna minute limit reached. Resume in a minute.")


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
        if name == "Adzuna":
            check_adzuna(db, s, history)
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
    size = s["AdzunaPageSize"] if name == "Adzuna" else 0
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
            if (
                automatic
                and place
                and progress.get("done")
                and not recent.get("cursor")
                and not (name == "Adzuna" and daily and available(recent))
            ):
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
            if name == "Adzuna" and scope.get("page"):
                return f"page {scope['page']}"
            return "continue" if scope.get("cursor") else initial

        today = status(recent, "checked", "new search")
        history = status(plan, "complete", "first batch")
        interval = "Past day" if name == "Adzuna" else "Today"
        return f"{label} · {interval} {today} · History {history}"
    if plan.get("paused"):
        return f"{label} · continuation paused. Restart this search or choose another scope."
    if plan.get("done"):
        return f"{label} · end of results. Restart to check for new listings."
    if name == "Adzuna":
        return f"{label} · page {plan.get('page', 1)}"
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
    requested = s["JSearchPages"] if name == "JSearch" and single and not test else 1
    jobs = []
    seen = set()
    plan = plan if plan is not None else query_plan(name, s, keyword, location, restart=True)
    # A numbered page is meaningful only with its original size. A standard
    # refresh can inherit progress saved by Expanded Adzuna after a fallback.
    if name == "Adzuna" and "page_size" in plan:
        s = {**s, "AdzunaPageSize": plan["page_size"]}
        # Keep the same order for the rest of this day's numbered pages,
        # including a refresh that changes back to standard mode.
        if "day" in plan:
            saved = set(plan.get("omit_sort", [])) & {"sort_by"}
            s["_adzunaOmit"] = saved.union(s.get("_adzunaOmit", ()))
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
        if name == "Adzuna":
            plan["pending"]["page_size"] = s["AdzunaPageSize"]
            if "day" in plan and s.get("_adzunaOmit"):
                plan["pending"]["omit_sort"] = sorted({"sort_by"}.intersection(s["_adzunaOmit"]))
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
            if name == "Adzuna":
                pages = 1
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
            if (not is_today and name == "JSearch") or not more or step["reserved"] < pages:
                break
    return list(jobs.values())


def batch_report(plan, name="JSearch"):
    recent = plan["recent"]
    calls = recent.get("calls", 0) + plan.get("calls", 0)
    label = plan["place"] or "United States"
    message = f"{label} · {calls} request{'s' if calls != 1 else ''} · credits reserved for today’s jobs {recent.get('spent', 0)}, history {plan.get('spent', 0)}"
    if name == "Adzuna":
        message = f"{label} · {calls} requests · past day {recent.get('spent', 0)} · history {plan.get('spent', 0)}"
    for title, scope in (("Today" if name == "JSearch" else "Past day", recent), ("History", plan)):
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
        and (name == "JSearch" or not available(recent.get("pending", recent)))
    ):
        message += " · US next"
    return message


def adzuna_reason(res, values):
    # Provider errors can repeat the full URL or identifiers. Extract only
    # diagnostic vocabulary from structured fields, never raw HTML or URLs.
    try:
        body = res.json()
    except ValueError:
        body = {}
    if not isinstance(body, dict):
        return ""
    words = set(
        """
        invalid missing unknown unsupported unrecognised unrecognized incorrect
        value parameter parameters input request bad error validation failed
        api key id app_key app_id authentication authorization access denied
        unauthorized forbidden credentials expired disabled inactive application
        account subscription plan required quota exceeded limit rate reached
        location country language page results_per_page where what max_days_old
        sort_by sort_dir date distance up down must be between and or is not
        a valid integer positive greater than less maximum minimum allowed
        available for this search field supplied no found invalidparameter
        invalidrequest invalidcredentials badrequest
    """.split()
    )
    reasons = []
    for field in ("exception", "error", "message", "error_description", "display"):
        message = body.get(field)
        if isinstance(message, dict):
            message = message.get("message")
        if not isinstance(message, str):
            continue
        for secret in values:
            if secret:
                message = message.replace(secret, " ")
        tokens = re.findall(r"[a-z0-9_]+", re.sub(r"https?://\S+", "", message.lower()))
        safe = " ".join(token for token in tokens[:32] if token in words)
        if safe and safe not in reasons:
            reasons.append(safe)
    return " / ".join(reasons)[:180]


# Translate a request into JSearch headers or Adzuna parameters. Limit error details so an
# authenticated URL cannot leak into the activity log.
def private_page(
    name, s, keyword, location, values, page, cursor, units, *, today=False, metrics=None
):
    term = keyword
    city = location
    headers = {"Accept": "application/json"}
    if name == "JSearch":
        url = "https://api.openwebninja.com/jsearch/search-v2"
        params = {
            "query": term
            + " in "
            + (
                city + ", United States"
                if city in STATE_NAMES.values()
                else city or "United States"
            ),
            "num_pages": units,
            "exclude_job_publishers": EXCLUDED_PUBLISHERS,
        }
        if today:
            params["date_posted"] = "today"
        if cursor:
            params["cursor"] = cursor
        headers["x-api-key"] = values[0]
    else:
        url = f"https://api.adzuna.com/v1/api/jobs/us/search/{page}"
        params = {
            "app_key": values[0],
            "app_id": values[1],
            "what": term,
            "results_per_page": s["AdzunaPageSize"],
        }
        if today:
            # Adzuna US accepts date sorting but rejects sort_dir.
            params.update(max_days_old=1, sort_by="date")
        if city:
            params["where"] = city
        # ExpandedSearch alone can omit optional fields during a diagnosis.
        # Credentials, endpoint and keyword remain fixed for every probe.
        for field in s.get("_adzunaOmit", ()):
            params.pop(field, None)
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
        if name == "Adzuna" and code in (400, 422):
            reason = adzuna_reason(res, values)
            hint = "Adzuna rejected the request."
            if reason:
                hint += " Provider detail · " + reason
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
        records = data.get(
            "results" if name == "Adzuna" else "data", data.get("jobs", data.get("results"))
        )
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
            if name == "JSearch" and job.sector == "Federal":
                # Do not treat an excluded-only page as a malformed response.
                # Its cursor and raw credit accounting still belong to this query.
                excluded += 1
                continue
            if name == "Adzuna":
                # Adzuna echoes app IDs in utm_source. Keep the original signed path and other parameters.
                parts = urlsplit(job.url)
                query = "&".join(
                    pair
                    for pair in parts.query.split("&")
                    if unquote_plus(pair.partition("=")[0]).lower()
                    not in {"utm_source", "app_id", "app_key"}
                )
                job.url = parts._replace(query=query).geturl()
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
    if name == "JSearch":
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
    count = str(info.get("count", ""))
    size = s["AdzunaPageSize"]
    more = (
        page * size < int(count) if count.isdecimal() and len(count) < 16 else len(records) >= size
    )
    return jobs, "", bool(records) and more


# Extract the fields actually available in each result. An Adzuna excerpt may still need a
# fuller description.
def convert(name, r):
    def pay(low, high):
        return " – ".join("$" + str(n) for n in (low, high) if n)

    if name == "Adzuna":
        location, country = adzuna_fields.location(r.get("location") or {})
        salary = (
            pay(r.get("salary_min"), r.get("salary_max"))
            if str(r.get("salary_is_predicted")) in ("0", "False")
            else ""
        )
        return Job(
            title=plain(r["title"]),
            company=plain(r["company"]["display_name"]),
            sector="Private",
            source=name,
            salary=salary,
            location=location,
            country=country,
            description=plain(r.get("description")),
            **adzuna_fields.contract(r),
            posted=(r.get("created") or "")[:10],
            url=r["redirect_url"],
            requisition=str(r["id"]) if r.get("id") is not None else "",
        )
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
    # Keep the chosen application link intact. Alternate ATS links can
    # identify a board even when the primary destination is an aggregator.
    from .public_sources import board

    hints = {
        board(o["apply_link"])
        for o in r.get("apply_options") or []
        if isinstance(o, dict) and isinstance(o.get("apply_link"), str)
    }
    job._board_hints = "\n".join(sorted(hints - {""})[:3])
    return job
