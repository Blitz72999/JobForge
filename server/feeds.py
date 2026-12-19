# Reads employer boards and USAJOBS. Each provider has a different response shape, but workflow
# receives Job objects with the same field names.
"""Only fixed public API hosts. A source line contains provider and board slug."""

import html
import json
import re
from datetime import UTC, datetime
from pathlib import Path
from time import monotonic

import httpx
import keyring
from bs4 import BeautifulSoup

from .jobs import BOARD_NAMES, Job, it_role


# Keep paragraph and list breaks for requirement parsing while removing markup from untrusted
# postings.
def plain(s):
    doc = BeautifulSoup(html.unescape(s or ""), "html.parser")
    # Inline emphasis must not split a sentence into separate requirements.
    for tag in doc.find_all(["p", "li", "div", "br", "h1", "h2", "h3", "h4", "tr"]):
        tag.insert_before("\n")
        tag.insert_after("\n")
    return "\n".join(line.strip() for line in doc.get_text().splitlines() if line.strip())[:48000]


def complete_text(description, sections):
    # Collect provider-supplied lists alongside the introduction. Some
    # providers repeat the entire description in their highlight arrays.
    body = plain(description)
    seen = " ".join(body.casefold().split())
    for label, values in sections:
        if not isinstance(values, list):
            values = [values]
        lines = []
        for value in values:
            if not isinstance(value, str):
                continue
            line = plain(value)
            normalized = " ".join(line.casefold().split())
            if line and normalized not in seen:
                seen += " " + normalized
                lines.append(line)
        if lines:
            body += "\n\n" + label + "\n" + "\n".join(lines)
        if len(body) >= 48000:
            break
    return body.strip()[:48000]


def federal_text(descriptor, details):
    # Full USAJOBS records mix lists of duties, HTML paragraphs and optional
    # strings. Keep the announcement order and never render provider markup.
    def lines(value):
        if isinstance(value, list):
            for item in value:
                yield from lines(item)
        elif isinstance(value, dict):
            yield from lines(value.get("Text") or value.get("Description") or value.get("Name"))
        elif isinstance(value, str) and value.strip():
            if "<" not in value and "&" not in value:
                yield from (x.strip() for x in value.splitlines() if x.strip())
                return
            # Preserve destinations hidden behind labels such as "email us".
            doc = BeautifulSoup(html.unescape(value), "html.parser")
            for a in doc.select("a[href]"):
                href = a["href"].strip()
                if href.lower().startswith("mailto:"):
                    href = href[7:].split("?")[0]
                elif not href.startswith("https://"):
                    continue
                if href and href not in a.get_text():
                    a.append(" (" + href + ")")
            for tag in doc.find_all(["p", "li", "div", "br", "h1", "h2", "h3", "h4", "tr"]):
                tag.insert_before("\n")
                tag.insert_after("\n")
            yield from (x.strip() for x in doc.get_text().splitlines() if x.strip())

    def section(*names):
        return "\n".join(
            dict.fromkeys(
                line
                for name in names
                for src in (details, descriptor)
                for line in lines(src.get(name))
            )
        )[:48000]

    qualifications = section("QualificationSummary", "Qualifications")
    education = section("Education", "EducationRequirements")
    evaluation = section("Evaluations", "HowYouWillBeEvaluated", "Evaluation")
    # Include substantive duties in matching and tailoring. Administrative
    # checklists and email addresses belong only in the application panel.
    sections = [
        ("Summary", section("JobSummary", "PositionSummary")),
        ("Duties", section("MajorDuties", "Duties")),
        ("Requirements", section("Requirements", "ConditionsOfEmployment", "KeyRequirements")),
        ("Qualifications", qualifications),
        ("Education", education),
        ("How you will be evaluated", evaluation),
    ]
    return dict(
        description="\n\n".join(f"{label}\n{body}" for label, body in sections if body)[:50000],
        specialized=qualifications,
        education=education,
        assessment=evaluation,
        documents=section("RequiredDocuments"),
        howToApply=section("HowToApply", "ApplicationInstructions"),
    )


TRAVEL = json.loads(Path(__file__).with_name("travel.json").read_text(encoding="utf8"))


# Prefer a supplied travel code and normalize text into the same buckets used by the federal
# filter.
def travel_label(*objects):
    for obj in objects:
        for field in (
            "TravelCode",
            "TravelPercentage",
            "TravelRequirement",
            "TravelRequired",
            "TravelPercentageCode",
        ):
            value = obj.get(field)
            if isinstance(value, list):
                value = value[0] if value else None
            if isinstance(value, dict):
                value = value.get("Code") if str(value.get("Code")) in TRAVEL else value.get("Name")
            if value is None or isinstance(value, bool):
                continue
            text = str(value).strip()
            if text in TRAVEL:
                return TRAVEL[text]
            if re.search(r"not required|no travel|^none$", text, re.I):
                return TRAVEL["0"]
            if re.search(r"occasional", text, re.I):
                return TRAVEL["1"]
            match = re.search(r"\b(\d{1,3})\s*(?:%|percent|$)", text, re.I)
            if match and int(match[1]) <= 100:
                for limit, code in ((0, "0"), (25, "2"), (50, "5"), (75, "7"), (100, "8")):
                    if int(match[1]) <= limit:
                        return TRAVEL[code]
    return ""


# USAJOBS may send an empty Name or an agency note alongside the actual
# work schedule / offering code. Keep the category separate from free text.
SCHEDULES = {
    "1": "Full-time",
    "2": "Part-time",
    "3": "Shift work",
    "4": "Intermittent",
    "5": "Job sharing",
    "6": "Multiple schedules",
}
OFFERINGS = {"15317": "Permanent", "15318": "Temporary", "15319": "Term"}


def federal_categories(descriptor, details, field, codes):
    alternate = (
        "PositionScheduleTypeCode" if field == "PositionSchedule" else "PositionOfferingTypeCode"
    )
    for obj in (descriptor, details):
        for key in (field, alternate, field + "Code"):
            raw = obj.get(key)
            labels = []
            for entry in raw if isinstance(raw, list) else [raw]:
                if isinstance(entry, dict):
                    code = str(entry.get("Code") or "").strip()
                    name = str(entry.get("Name") or "").strip()
                else:
                    name = code = str(entry or "").strip()
                label = codes.get(code) or codes.get(name)
                if (
                    not label
                    and name
                    and not name.isdigit()
                    and name.lower() not in {"n/a", "unknown", "not listed"}
                ):
                    label = next(
                        (
                            v
                            for v in codes.values()
                            if v.lower().replace("-", " ") == name.lower().replace("-", " ")
                        ),
                        name,
                    )
                if label and label not in labels:
                    labels.append(label)
            if labels:
                return ", ".join(labels)
    return ""


class IncompleteSearch(Exception):
    def __init__(self, jobs, reason):
        super().__init__(reason)
        self.jobs = jobs


# Compare received items with the provider total. Repeated pages or an early end must not look
# like a successful full search.
def usa_pages(url, headers, params):
    page = 1
    received = 0
    seen = set()
    while True:
        res = httpx.get(url, headers=headers, params={**params, "Page": page}, timeout=40)
        res.raise_for_status()
        result = res.json()["SearchResult"]
        items = result["SearchResultItems"]
        total = int(result.get("SearchResultCountAll") or 0)
        pages = int((result.get("UserArea") or {}).get("NumberOfPages") or 0)
        if not items:
            if total > received or (page > 1 and page <= pages):
                raise ValueError("Early end")
            break
        ids = {
            str(item.get("MatchedObjectId") or item["MatchedObjectDescriptor"]["PositionURI"])
            for item in items
        }
        if not ids - seen:
            raise ValueError("Repeated page")
        seen.update(ids)
        yield items
        received += len(items)
        if total:
            if received >= total:
                break
        elif pages:
            if page >= pages:
                break
        elif len(items) < params["ResultsPerPage"]:
            break
        page += 1


# Convert each page as it arrives and track missing travel data separately. Preserve readable
# results when a later page fails.
def usa_search(url, headers, params, slug):
    jobs = []
    unreadable = 0
    missing = {}
    try:
        for items in usa_pages(url, headers, params):
            batch = normalize("USAJOBS", slug, items)
            jobs.extend(batch)
            unreadable += len(items) - len(batch)
            by_url = {
                a["MatchedObjectDescriptor"]["PositionURI"]: str(a["MatchedObjectId"])
                for a in items
                if a.get("MatchedObjectId")
                and (a.get("MatchedObjectDescriptor") or {}).get("PositionURI")
            }
            for j in batch:
                if j.url in by_url and not travel_label({"TravelRequirement": j.travel}):
                    missing[by_url[j.url]] = j
    except (httpx.HTTPError, KeyError, ValueError, TypeError, AttributeError) as exc:
        if not jobs:
            raise
        status = getattr(getattr(exc, "response", None), "status_code", None)
        raise IncompleteSearch(
            jobs,
            f"Incomplete search after {len(jobs)} readable postings. Retry to finish."
            + (f" HTTP {status}" if status else ""),
        ) from exc
    # Some Full responses omit travel. Match IDs in the official filtered summaries.
    if missing:
        labels = {}
        try:
            for code, label in TRAVEL.items():
                query = {**params, "Fields": "Min", "ResultsPerPage": 500, "TravelPercentage": code}
                for items in usa_pages(url, headers, query):
                    for item in items:
                        key = str(item.get("MatchedObjectId"))
                        if key in missing:
                            labels.setdefault(key, set()).add(label)
        except (httpx.HTTPError, KeyError, ValueError, TypeError, AttributeError) as exc:
            raise IncompleteSearch(
                jobs, "Postings retrieved, but travel lookup was incomplete. Refresh to retry."
            ) from exc
        for key, values in labels.items():
            if len(values) == 1:
                missing[key].travel = next(iter(values))
    if unreadable:
        raise IncompleteSearch(jobs, f"{unreadable} unreadable postings skipped.")
    return jobs


# Keep posting IDs before the IT filter runs. Expiration uses this inventory to distinguish an
# omitted listing from a filtered title.
class BoardJobs(list):
    """Retain the unfiltered ID inventory, even for ads excluded by the IT filter."""

    def __init__(self, jobs, records, complete=True):
        super().__init__(jobs)
        self.inventory = {str(r["id"]) for r in records if r.get("id") and r.get("isListed", True)}
        self.complete = complete and all(r.get("id") for r in records)


# Resolve a configured provider and board slug to a fixed API host. USAJOBS uses credentials
# and its own paging routine.
def fetch(line, keyword=""):
    provider, _, slug = line.strip().partition(" ")
    if not re.fullmatch(r"[\w-]{1,80}", slug):
        raise ValueError("Use a provider followed by a board slug or USAJOBS keyword")
    endpoints = {
        "Greenhouse": f"https://boards-api.greenhouse.io/v1/boards/{slug}/jobs?content=true",
        "Lever": f"https://api.lever.co/v0/postings/{slug}?mode=json",
        "Ashby": f"https://api.ashbyhq.com/posting-api/job-board/{slug}?includeCompensation=true",
        "SmartRecruiters": f"https://api.smartrecruiters.com/v1/companies/{slug}/postings?limit=100",
        "USAJOBS": "https://data.usajobs.gov/api/search",
    }
    if provider not in endpoints:
        raise ValueError("Unsupported public feed")
    params = {}
    headers = {}
    if provider == "USAJOBS":
        headers = {
            "User-Agent": keyring.get_password("JobForge", "usermail"),
            "Authorization-Key": keyring.get_password("JobForge", "usakey"),
        }
        if not all(headers.values()):
            raise ValueError("Set USAJOBS credentials")
        params = {"ResultsPerPage": 100, "Fields": "Full"}
        if re.fullmatch(r"\d{4}", slug):
            params["JobCategoryCode"] = slug
        if keyword or "JobCategoryCode" not in params:
            params["Keyword"] = keyword or slug
        return usa_search(endpoints[provider], headers, params, slug)
    res = httpx.get(endpoints[provider], headers=headers, params=params or None, timeout=20)
    res.raise_for_status()
    data = res.json()
    if provider == "SmartRecruiters":
        return smart_pages(endpoints[provider], slug, data)
    records = data if provider == "Lever" else data["jobs"]
    if not isinstance(records, list):
        raise ValueError("Invalid board inventory")
    total = (
        len(records) if provider == "Lever" else (data.get("meta") or {}).get("total", len(records))
    )
    if provider == "Lever":
        data = [a for a in data if it_role({"title": a.get("text") or ""})]
    if provider == "Ashby":
        data["jobs"] = [
            a
            for a in data["jobs"]
            if a.get("isListed", True) and it_role({"title": a.get("title") or ""})
        ]
    if provider == "Greenhouse":
        data["jobs"] = [a for a in data["jobs"] if it_role({"title": a.get("title") or ""})]
    jobs = normalize(provider, slug, data)
    expected = len(data if provider == "Lever" else data["jobs"])
    return BoardJobs(jobs, records, len(jobs) == expected and len(records) == total)


# Map provider-specific titles, links, dates and qualifications onto the common Job schema
# before duplicate checks.
def normalize(provider, slug, data):
    jobs = []
    records = (
        data
        if isinstance(data, list)
        else data.get(
            "jobs", data.get("content", data.get("SearchResult", {}).get("SearchResultItems", []))
        )
    )
    for a in records:
        try:
            j = dict(
                company=BOARD_NAMES.get(f"{provider} {slug}", slug.replace("-", " ").title()),
                sector="Private",
                source=provider,
                requisition=str(a.get("id") or ""),
            )
            if provider == "USAJOBS":
                b = a["MatchedObjectDescriptor"]
                d = (b.get("UserArea") or {}).get("Details") or {}
                pay = (b.get("PositionRemuneration") or [{}])[0]
                grade = (b.get("JobGrade") or [{}])[0].get("Code", "")
                low, high = str(d.get("LowGrade") or ""), str(d.get("HighGrade") or "")
                grades = "–".join(dict.fromkeys(f"{grade}-{g}" for g in [low, high] if g))
                codes = [
                    str(x["Code"]).zfill(4) for x in b.get("JobCategory") or [] if x.get("Code")
                ]
                series = (
                    slug
                    if slug in codes or (slug.isdigit() and not codes)
                    else next((c for c in codes if not c.endswith("00")), codes[0] if codes else "")
                )
                countries = {x.get("CountryCode") for x in b.get("PositionLocation") or []}
                country = next(
                    (
                        c
                        for c in countries
                        if c
                        and c.lower() in {"us", "usa", "united states", "united states of america"}
                    ),
                    "",
                )

                def yesno(key):
                    val = d.get(key)
                    if val is None:
                        return ""
                    return {"true": "Yes", "false": "No", "1": "Yes", "0": "No"}.get(
                        str(val).lower(), str(val)
                    )

                schedule = federal_categories(b, d, "PositionSchedule", SCHEDULES)
                j.update(
                    title=b["PositionTitle"],
                    company=b["OrganizationName"],
                    url=b["PositionURI"],
                    location=b["PositionLocationDisplay"],
                    requisition=b["PositionID"],
                    sector="Federal",
                    schedule=schedule,
                    employment=schedule,
                    appointment=federal_categories(b, d, "PositionOfferingType", OFFERINGS),
                    travel=travel_label(d, b),
                    relocation=yesno("Relocation") or yesno("RelocationExpensesReimbursed"),
                    telework=yesno("TeleworkEligible") or yesno("TeleworkEligibility"),
                    mode="Remote" if yesno("RemoteIndicator") == "Yes" else "",
                    salary=" - ".join(
                        str(pay[k]) for k in ("MinimumRange", "MaximumRange") if pay.get(k)
                    )
                    + " "
                    + str(pay.get("Description") or ""),
                    **federal_text(b, d),
                    eligibility=str((d.get("WhoMayApply") or {}).get("Name", "")),
                    series=series,
                    country=country,
                    grade=grades,
                    deadline=b["ApplicationCloseDate"][:10],
                    posted=b["PublicationStartDate"][:10],
                )
            elif provider == "Lever":
                j.update(
                    title=a["text"],
                    country=a.get("country") or "",
                    posted=datetime.fromtimestamp(a["createdAt"] / 1000, UTC).date().isoformat()
                    if a.get("createdAt")
                    else "",
                    location=a["categories"].get("location", ""),
                    description=plain(
                        (a.get("description") or a.get("descriptionPlain") or "")
                        + "\n"
                        + "\n".join(x["text"] + "\n" + x["content"] for x in a.get("lists", []))
                        + "\n"
                        + (a.get("additional") or a.get("additionalPlain") or "")
                    ),
                    url=a["hostedUrl"],
                    employment=a["categories"].get("commitment", ""),
                    mode=a.get("workplaceType", "").title(),
                )
            elif provider == "Greenhouse":
                j.update(
                    title=a["title"],
                    company=a.get("company_name")
                    or ("SentinelOne" if slug == "sentinellabs" else j["company"]),
                    sector="Private",
                    location=a["location"]["name"],
                    description=plain(a["content"]),
                    url=a["absolute_url"],
                    posted=(a.get("first_published") or "")[:10],
                )
            elif provider == "Ashby":
                sites = [a, *(a.get("secondaryLocations") or [])]
                countries = {
                    ((site.get("address") or {}).get("postalAddress") or {}).get("addressCountry")
                    for site in sites
                }
                country = next(
                    (c for c in countries if c and c.lower() in {"us", "usa", "united states"}), ""
                )
                j.update(
                    title=a["title"],
                    location="; ".join(
                        dict.fromkeys(site["location"] for site in sites if site.get("location"))
                    ),
                    country=country or (next(iter(countries)) if len(countries) == 1 else "") or "",
                    description=plain(a["descriptionPlain"]),
                    url=a["jobUrl"],
                    posted=a["publishedAt"][:10],
                    mode=a.get("workplaceType") or "",
                    employment=a.get("employmentType") or "",
                    salary=(a.get("compensation") or {}).get("compensationTierSummary") or "",
                )
            else:
                j.update(
                    title=a["name"],
                    country=a["location"].get("country") or "",
                    mode="Remote"
                    if a["location"].get("remote")
                    else "Hybrid"
                    if a["location"].get("hybrid")
                    else "",
                    employment=(a.get("typeOfEmployment") or {}).get("label") or "",
                    company=a["company"]["name"],
                    location=a["location"].get("fullLocation") or a["location"].get("city", ""),
                    url=f"https://jobs.smartrecruiters.com/{slug}/{a['id']}",
                    posted=a["releasedDate"][:10],
                )
            jobs.append(Job(**j))
        except (
            KeyError,
            ValueError,
            IndexError,
            TypeError,
            AttributeError,
            OverflowError,
            OSError,
        ):
            continue
    if records and not jobs:
        raise ValueError("No readable postings")
    return jobs


# Advance offsets using all rows received. Counting only IT jobs would make overlapping
# requests and could miss the end of the board.
def smart_pages(url, slug, data):
    # Offsets count all listings, including the ones excluded by the IT filter.
    rows = data["content"]
    total = int(data.get("totalFound", len(rows)))
    offset = len(rows)
    seen = {a.get("id") for a in rows}
    failure = ""
    while offset < total:
        try:
            if not offset:
                raise ValueError()
            response = httpx.get(f"{url}&offset={offset}", timeout=20)
            response.raise_for_status()
            page = response.json()
            batch = page["content"]
            if int(page.get("offset", offset)) != offset or not batch:
                raise ValueError()
            fresh = [a for a in batch if a.get("id") not in seen]
            if not fresh:
                raise ValueError()
            seen.update(a.get("id") for a in fresh)
            rows.extend(fresh)
            offset += len(batch)
        except (httpx.HTTPError, KeyError, ValueError, TypeError, AttributeError):
            failure = f"Incomplete board after {offset} of {total} postings. Refresh to retry."
            break
    jobs = normalize(
        "SmartRecruiters", slug, [a for a in rows if it_role({"title": a.get("name") or ""})]
    )
    if failure:
        raise IncompleteSearch(jobs, failure)
    return BoardJobs(
        jobs,
        rows,
        len(seen) == total
        and data.get("totalFound") is not None
        and not data.get("offset")
        and len(jobs) == sum(it_role({"title": a.get("name") or ""}) for a in rows),
    )


# Avoid fetching detail pages again for known requisitions. Return the miss count so workflow
# can mark partial results.
def smart_details(slug, jobs, known):
    """Fetch only new IT ads, using fixed public paths and a bounded time budget."""
    ready = []
    deadline = monotonic() + 35
    with httpx.Client(timeout=7) as client:
        for job in jobs:
            key = job.requisition
            if key in known:
                ready.append(job)
                continue
            if monotonic() >= deadline or not re.fullmatch(r"[0-9]+", key):
                continue
            try:
                response = client.get(
                    f"https://api.smartrecruiters.com/v1/companies/{slug}/postings/{key}"
                )
                if response.status_code == 429:
                    deadline = 0
                response.raise_for_status()
                data = response.json()
                sections = data["jobAd"]["sections"]
                text = plain(
                    "\n".join(
                        (sections.get(k) or {}).get("text") or ""
                        for k in ["jobDescription", "qualifications", "additionalInformation"]
                    )
                )
                if str(data["id"]) != key or not text or data.get("active") is False:
                    continue
                url = data.get("postingUrl") or ""
                ready.append(
                    Job(
                        **{
                            **job.model_dump(),
                            "description": text,
                            "required": plain((sections.get("qualifications") or {}).get("text")),
                            "url": url
                            if url.startswith("https://jobs.smartrecruiters.com/")
                            else job.url,
                        }
                    )
                )
            except (httpx.HTTPError, KeyError, ValueError, TypeError, AttributeError):
                continue
    return ready, len(jobs) - len(ready)
