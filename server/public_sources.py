# Description queue adapters for public postings. A listing supplies identifiers,
# never a request host, arbitrary path, query string, cookies or credentials.
import json
import re
from collections import defaultdict
from urllib.parse import urlsplit
from urllib.robotparser import RobotFileParser

import httpx
from sqlalchemy import select as sql_select

from . import enrichment, feeds
from .db import Record, latest
from .employer_pages import AGENT, SITES, extract, select
from .jobs import BOARD_NAMES, key

HOSTS = {
    "boards.greenhouse.io": "Greenhouse",
    "job-boards.greenhouse.io": "Greenhouse",
    "jobs.lever.co": "Lever",
    "jobs.ashbyhq.com": "Ashby",
    "jobs.smartrecruiters.com": "SmartRecruiters",
}
DIRECTORY = "verified_employer_boards"


def board(url):
    # Restrict discovery to known ATS job routes. Ignore invite, tracking and
    # application URLs on unrelated sites, including lookalike subdomains.
    try:
        link = urlsplit(url)
    except ValueError:
        return ""
    provider = HOSTS.get(link.netloc)
    match = re.fullmatch(r"/([a-zA-Z0-9_-]{1,80})/(?:jobs/)?[a-zA-Z0-9_-]+(?:/apply)?/?", link.path)
    if link.scheme != "https" or not provider or not match:
        return ""
    return provider + " " + match[1]


def details(ad):
    # Build a clean public details path from an Adzuna job ID. Never open an
    # affiliate redirect, or copy its signed or account-specific parameters.
    link = urlsplit(ad.get("url", ""))
    if link.scheme != "https" or link.netloc not in {"www.adzuna.com", "adzuna.com"}:
        return ""
    match = re.fullmatch(r"/(?:jobs/land/ad|land/ad|details)/(\d{1,18})/?", link.path)
    if match and ad.get("requisition") in (None, "", match[1]):
        return "/details/" + match[1]
    return ""


def directory(db, config):
    # The cache is keyed by normalized employer, not by title. A different
    # saved JSearch position can reveal the board for an incomplete listing.
    known = defaultdict(set)
    if config["boards_enabled"]:
        lines = set(config["boards"].splitlines())
        if config["discover"]:
            lines.update(latest(db, DIRECTORY).values())
        for line in lines:
            if re.fullmatch(r"(?:Greenhouse|Lever|Ashby|SmartRecruiters) [\w-]{1,80}", line):
                known[key(BOARD_NAMES.get(line, line.split()[1]))].add(line)
        if config["discover"]:
            # Dashboard polling should not deserialize every draft and
            # resume to identify the few supported ATS application links.
            fields = ("company", "source", "url")
            query = sql_select(*(Record.body[k].as_string() for k in fields)).where(
                Record.kind == "job", Record.body["manualEntry"].as_boolean().is_not(True)
            )
            for company, source, url in db.execute(query):
                if not source or source.split(" · ")[0] not in enrichment.SOURCES | {"Adzuna"}:
                    continue
                line = board(url or "")
                if line and company:
                    known[enrichment.role(dict(company=company, title=""))[0]].add(line)
            for company, line in latest(db, DIRECTORY).items():
                known[company].add(line)
    return {
        company: sorted(line for line in lines if line.split()[0] not in config["pausedFeeds"])[:3]
        for company, lines in known.items()
    }


def supported(ad, config):
    company = enrichment.role(ad)[0]
    return bool(
        config["public"] and (company in SITES or details(ad)) or config["directory"].get(company)
    )


def structured(pages, ad, path):
    host = "www.adzuna.com"
    rules = RobotFileParser()
    rules.parse(pages.read(host, "/robots.txt").splitlines())
    delay = max(2, rules.crawl_delay(AGENT) or 0)
    if delay > 30 or not rules.can_fetch(AGENT, "https://" + host + path):
        return None, ""
    try:
        html = pages.read(host, path, delay)
    except httpx.HTTPStatusError as exc:
        # Resolve only a recognized board identity. Never contact a redirect
        # target or propagate its tracking query to a third party.
        if exc.response.is_redirect:
            return None, board(exc.response.headers.get("location", ""))
        raise
    company, title = enrichment.role(ad)
    item = extract(company, html)
    if not item or enrichment.role(dict(item, company=company))[1] != title:
        return None, ""
    item["url"] = "https://" + host + path
    # Only structured job links qualify. Advertising links and unrelated jobs
    # embedded elsewhere on the page cannot introduce new boards.
    line = board(item.pop("original", ""))
    return item, line


def inventory(pages, line, ad):
    # Use the same public APIs and normalizers as regular feed refreshes.
    # Cache each inventory across jobs, requesting SmartRecruiters details
    # only for matching titles rather than fetching every job individually.
    provider, slug = line.split()
    if not re.fullmatch(r"[a-zA-Z0-9_-]{1,80}", slug):
        return []
    endpoint = {
        "Greenhouse": ("boards-api.greenhouse.io", f"/v1/boards/{slug}/jobs?content=true"),
        "Lever": ("api.lever.co", f"/v0/postings/{slug}?mode=json"),
        "Ashby": ("api.ashbyhq.com", f"/posting-api/job-board/{slug}?includeCompensation=true"),
        "SmartRecruiters": ("api.smartrecruiters.com", f"/v1/companies/{slug}/postings?limit=100"),
    }[provider]
    data = json.loads(pages.read(*endpoint))
    if provider == "Ashby":
        data = [r for r in data["jobs"] if r.get("isListed", True)]
    candidates = []
    for job in feeds.normalize(provider, slug, data):
        item = job.model_dump()
        # Location verification below treats US cities as domestic. Reject
        # a conflicting structured country before constructing that candidate.
        if item.get("country") and key(item["country"]) not in enrichment.US:
            continue
        if enrichment.role(item) != enrichment.role(ad):
            continue
        if provider == "SmartRecruiters":
            if not re.fullmatch(r"\d+", job.requisition):
                continue
            detail = json.loads(
                pages.read(endpoint[0], f"/v1/companies/{slug}/postings/{job.requisition}")
            )
            if str(detail["id"]) != job.requisition or detail.get("active") is False:
                continue
            sections = detail["jobAd"]["sections"]
            item["description"] = feeds.plain(
                "\n".join(
                    (sections.get(k) or {}).get("text") or ""
                    for k in ("jobDescription", "qualifications", "additionalInformation")
                )
            )
        if not item["url"].startswith("https://"):
            continue
        item.update(locations=[job.location], board=line)
        candidates.append(item)
        if len(candidates) >= 4:
            break
    return candidates


def lookup(pages, ad, config):
    company = enrichment.role(ad)[0]
    if config["public"] and company in SITES:
        donor, reason, options = pages.lookup(ad)
        if donor or options or not config["directory"].get(company):
            return donor, reason, options
    lines = list(config["directory"].get(company, []))
    options = []
    for line in lines:
        options.extend(inventory(pages, line, ad))
    if not options and config["public"] and (path := details(ad)):
        item, line = structured(pages, ad, path)
        if (
            config["boards_enabled"]
            and config["discover"]
            and line
            and line not in lines
            and line.split()[0] not in config["pausedFeeds"]
        ):
            options.extend(inventory(pages, line, ad))
        if item and not options:
            options.append(item)
    # Provider IDs are independent. Require text or an explicit reference,
    # and use the normal ambiguity checks before saving any new feed.
    usable = [
        item
        for item in options
        if max(180, len(ad["description"]) + 80) <= len(item["description"]) < 48000
        and not item["description"].endswith(("...", "…"))
    ]
    donor, reason = select(ad, usable)
    return donor, reason, usable[:4]
