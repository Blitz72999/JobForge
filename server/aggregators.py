"""Opt-in, metered job searches. Credentials never enter the record store."""

from datetime import date, timedelta
from threading import Lock
from urllib.parse import unquote_plus, urlsplit

import httpx
import keyring

from .db import Session, add, latest
from .feeds import IncompleteSearch, plain
from .jobs import Job

KEYS = {
    "JSearch": ("jsearch_key",),
    "Adzuna": ("adzuna_key", "adzuna_id"),
    "USAJOBS": ("usakey", "usermail"),
}
lock = Lock()


class SourceError(Exception):
    pass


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


def private_search(name, s, keyword, location, *, test=False):
    """Reserve credits before sending a batch. Never retry a billable request silently."""
    single = test or s["singleApiRequest"]
    limit = 1 if single else s[name + "Pages"]
    requested = s["JSearchPages"] if name == "JSearch" and single and not test else 1
    jobs = []
    seen = set()
    cursors = set()
    cursor = ""
    values = credentials(name)
    for page in range(1, limit + 1):
        try:
            units = reserve(name, s, requested)
            batch, cursor, more = private_page(
                name, s, keyword, location, values, page, cursor, units
            )
        except SourceError as exc:
            if page == 1:
                raise
            raise IncompleteSearch(jobs, f"Stopped before completing page {page}. {exc}") from exc
        before = len(jobs)
        for job in batch:
            key = job.requisition or job.url
            if key not in seen:
                jobs.append(job)
                seen.add(key)
        if batch and len(jobs) == before:
            raise IncompleteSearch(jobs, f"Repeated listings on page {page}. Pagination stopped.")
        if not more or page == limit:
            break
        if cursor:
            if cursor in cursors:
                raise IncompleteSearch(jobs, f"Repeated cursor on page {page}. Pagination stopped.")
            cursors.add(cursor)
    return jobs, units if single else page, more


def private_page(name, s, keyword, location, values, page, cursor, units):
    term = keyword.strip() or s["apiQuery"]
    city = location.strip() or s["apiLocation"]
    headers = {"Accept": "application/json"}
    if name == "JSearch":
        url = "https://api.openwebninja.com/jsearch/search-v2"
        params = {
            "query": term + " in " + (city or "United States"),
            "num_pages": units,
        }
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
        if city:
            params["where"] = city
    try:
        res = httpx.get(
            url,
            params=params,
            headers=headers,
            timeout=120 if units > 1 else 45,
            follow_redirects=False,
        )
    except httpx.TimeoutException:
        raise SourceError("Request timed out. Retry later or narrow the search.") from None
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
            hint += " Try a smaller Adzuna page size in Job Source Settings."
        if name == "JSearch" and code in (401, 403):
            hint += " Use an OpenWeb Ninja key, not a RapidAPI key."
        raise SourceError(f"HTTP {code} · {hint}")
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
    jobs = []
    unsafe = 0
    for row in records:
        try:
            job = convert(name, row)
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
    if records and not jobs:
        raise SourceError(
            f"Received {len(records)} listings. {unsafe} blocked for exposed credentials, {len(records) - unsafe} missing required details or valid links."
        )
    info = data if isinstance(data, dict) else {}
    if name == "JSearch":
        # Only pass opaque tokens to the same fixed API host. Empty pages may still advance.
        for part in (info, info.get("data"), info.get("pagination"), info.get("meta")):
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


def convert(name, r):
    def pay(low, high):
        return " – ".join("$" + str(n) for n in (low, high) if n)

    if name == "Adzuna":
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
            location=(r.get("location") or {}).get("display_name") or "",
            description=plain(r.get("description")),
            employment=" ".join(
                x.replace("_", " ") for x in [r.get("contract_time"), r.get("contract_type")] if x
            ),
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
    highlights = (r.get("job_highlights") or {}).get("Qualifications") or []
    salary = pay(r.get("job_min_salary"), r.get("job_max_salary"))
    return Job(
        title=r["job_title"],
        company=r["employer_name"],
        sector="Private",
        source=name + (" · " + publisher if publisher else ""),
        salary=r.get("job_salary_string")
        or ((salary + " " + (r.get("job_salary_period") or "")).strip() if salary else ""),
        location=", ".join(x for x in [r.get("job_city"), r.get("job_state")] if x)
        or r.get("job_location")
        or r.get("job_country")
        or "",
        country=r.get("job_country") or "",
        description=plain(r.get("job_description")),
        required="\n".join(highlights) if isinstance(highlights, list) else str(highlights),
        mode="Remote" if r.get("job_is_remote") else "",
        employment=r.get("job_employment_type") or "",
        posted=(r.get("job_posted_at_datetime_utc") or "")[:10],
        deadline=(r.get("job_offer_expiration_datetime_utc") or "")[:10],
        url=link,
        requisition=str(r["job_id"]) if r.get("job_id") is not None else "",
    )
