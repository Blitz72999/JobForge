# Description queue adapters for public postings. A listing supplies identifiers,
# never a request host, arbitrary path, query string, cookies or credentials.
import json
import re
from collections import defaultdict
from urllib.parse import urlsplit
from urllib.robotparser import RobotFileParser
from xml.etree.ElementTree import ParseError

import httpx
from sqlalchemy import select as sql_select

from . import enrichment, feeds
from . import enrichment_stats as stats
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
# Candidate routes are hints only. A board joins regular refreshes only
# after a confirmed opening, with discovery and the provider enabled.
CANDIDATES = {
    "Greenhouse cloudflare": "Cloudflare",
    "Greenhouse datadog": "Datadog",
    "Greenhouse gitlab": "GitLab",
    "Greenhouse elastic": "Elastic",
    "Greenhouse mongodb": "MongoDB",
    "Greenhouse canonical": "Canonical",
    "Greenhouse stripe": "Stripe",
    "Greenhouse discord": "Discord",
    "Greenhouse dropbox": "Dropbox",
    "Greenhouse spacex": "SpaceX",
    "Lever plaid": "Plaid",
    "Lever zoox": "Zoox",
    "Ashby openai": "OpenAI",
    "Ashby ramp": "Ramp",
    "SmartRecruiters Visa": "Visa",
    "SmartRecruiters PaloAltoNetworks": "Palo Alto Networks",
}
API_HOSTS = {
    "Greenhouse": "boards-api.greenhouse.io",
    "Lever": "api.lever.co",
    "Ashby": "api.ashbyhq.com",
    "SmartRecruiters": "api.smartrecruiters.com",
}
PUBLIC_HOST = "www.adzuna.com"
DIRECTORY = "verified_employer_boards"


def board(url):
    # Restrict discovery to known ATS job routes. Ignore invite, tracking and
    # application URLs on unrelated sites, including lookalike subdomains.
    try:
        link = urlsplit(url)
    except ValueError:
        return ""
    provider = HOSTS.get(link.netloc.lower())
    # Greenhouse also embeds its job board using a tenant and numeric job ID.
    # Only extract validated identifiers. Never forward the original query.
    if provider == "Greenhouse" and link.scheme == "https" and link.path == "/embed/job_app":
        from urllib.parse import parse_qs

        params = parse_qs(link.query)
        slug = params.get("for", [""])[0]
        if re.fullmatch(r"[a-zA-Z0-9_-]{1,80}", slug) and re.fullmatch(
            r"[0-9]+", params.get("token", [""])[0]
        ):
            return "Greenhouse " + slug
        return ""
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
            lines.update(CANDIDATES)
        for line in lines:
            if re.fullmatch(r"(?:Greenhouse|Lever|Ashby|SmartRecruiters) [\w-]{1,80}", line):
                known[key(BOARD_NAMES.get(line, CANDIDATES.get(line, line.split()[1])))].add(line)
        if config["discover"]:
            # Dashboard polling should not deserialize every draft and
            # resume to identify the few supported ATS application links.
            fields = ("company", "source", "url", "boardHints")
            query = sql_select(*(Record.body[k].as_string() for k in fields)).where(
                Record.kind == "job", Record.body["manualEntry"].as_boolean().is_not(True)
            )
            for company, source, url, hints in db.execute(query):
                if not source or source.split(" · ")[0] not in enrichment.SOURCES | {"Adzuna"}:
                    continue
                # Only validated provider names and tenant IDs are stored
                # from secondary JSearch links. Never follow their raw URLs.
                if company:
                    name = enrichment.role(dict(company=company, title=""))[0]
                    for line in [board(url or ""), *(hints or "").splitlines()]:
                        if re.fullmatch(
                            r"(?:Greenhouse|Lever|Ashby|SmartRecruiters) [a-zA-Z0-9_-]{1,80}", line
                        ):
                            known[name].add(line)
            for company, line in latest(db, DIRECTORY).items():
                known[company].add(line)
    return {
        company: sorted(line for line in lines if line.split()[0] not in config["pausedFeeds"])[:3]
        for company, lines in known.items()
    }


def supported(ad, config):
    company = enrichment.role(ad)[0]
    return bool(
        config["public"]
        and (company in SITES or (config.get("adzuna_pages", True) and details(ad)))
        or config["directory"].get(company)
    )


def structured(pages, ad, path):
    host = "www.adzuna.com"
    rules = RobotFileParser()
    rules.parse(pages.read(host, "/robots.txt").splitlines())
    delay = max(2, rules.crawl_delay(AGENT) or 0)
    if delay > 30 or not rules.can_fetch(AGENT, "https://" + host + path):
        raise stats.Restricted
    try:
        html = pages.read(host, path, delay)
    except httpx.HTTPStatusError as exc:
        # Resolve only a recognized board identity. Never contact a redirect
        # target or propagate its tracking query to a third party.
        if exc.response.is_redirect:
            line = board(exc.response.headers.get("location", ""))
            if not line:
                raise
            return None, line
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
        "Greenhouse": ("boards-api.greenhouse.io", f"/v1/boards/{slug}/jobs"),
        "Lever": ("api.lever.co", f"/v0/postings/{slug}?mode=json"),
        "Ashby": ("api.ashbyhq.com", f"/posting-api/job-board/{slug}"),
        "SmartRecruiters": ("api.smartrecruiters.com", f"/v1/companies/{slug}/postings?limit=100"),
    }[provider]
    data = json.loads(pages.read(*endpoint))
    if provider == "Greenhouse":
        # Full boards routinely exceed the public reader's size budget.
        # Cache the compact index and fetch only matching, numeric job IDs.
        matches = []
        for entry in data["jobs"]:
            identifier = str(entry.get("id", ""))
            if not re.fullmatch(r"[0-9]{1,20}", identifier) or not isinstance(
                entry.get("title"), str
            ):
                continue
            if enrichment.role(
                dict(company=ad["company"], title=entry["title"])
            ) != enrichment.role(ad):
                continue
            detail = json.loads(pages.read(endpoint[0], f"{endpoint[1]}/{identifier}"))
            if str(detail.get("id")) == identifier:
                matches.append({**entry, **detail})
            if len(matches) >= 4:
                break
        data = matches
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


def routes(ad, config):
    # Each route has a fixed origin, a display name and an optional board ID.
    # Prefer independent employer data before the aggregator fallback.
    company = enrichment.role(ad)[0]
    info = ad.get("employerCheck", {})
    public = config["public"] and not info.get("retiredPage")
    new_site = config["public"] and company in SITES and info.get("source") == stats.PUBLIC
    if (public and company in SITES) or new_site:
        yield SITES[company][0], stats.EMPLOYER, ""
    for line in config["directory"].get(company, []):
        if line not in info.get("retiredBoards", []):
            name = line.split()[0]
            yield API_HOSTS[name], name, line
    # A blocked Adzuna website can be switched off independently of
    # permitted employer pages. This never toggles paid API discovery.
    if public and config.get("adzuna_pages", True) and details(ad):
        yield PUBLIC_HOST, stats.PUBLIC, ""


def lookup(pages, ad, config, trace):
    # Isolate failures by origin. A paused board must not block another
    # provider. Preserve temporary errors if no independent source succeeds.
    options = []
    failures = []
    reason = ""
    lines = config["directory"].get(enrichment.role(ad)[0], [])

    def complete(item):
        return max(180, len(ad["description"]) + 80) <= len(
            item["description"]
        ) < 48000 and not item["description"].rstrip().endswith(("...", "…", "…]", "...]"))

    for host, method, line in routes(ad, config):
        # An equally short board excerpt should not suppress the fallback.
        if method == stats.PUBLIC and any(complete(item) for item in options):
            break
        trace.append(method)
        try:
            if method == stats.EMPLOYER:
                donor, reason, alternatives = pages.lookup(ad)
                if donor:
                    return donor, reason, alternatives
                options.extend(alternatives)
            elif line:
                options.extend(inventory(pages, line, ad))
            else:
                item, discovered = structured(pages, ad, details(ad))
                if item:
                    options.append(item)
                if (
                    config["boards_enabled"]
                    and config["discover"]
                    and discovered
                    and discovered not in lines
                    and discovered.split()[0] not in config["pausedFeeds"]
                ):
                    trace.append(discovered.split()[0])
                    found = inventory(pages, discovered, ad)
                    if any(complete(option) for option in found):
                        options = found
        except (
            httpx.HTTPError,
            ValueError,
            ParseError,
            KeyError,
            TypeError,
            AttributeError,
            RecursionError,
            IndexError,
        ) as exc:
            # A cooldown prevents a lookup entirely. Keep it out of checked
            # totals, but retain the source if the whole job has to wait.
            name = trace[-1]
            if isinstance(exc, stats.CoolingDown):
                trace.pop()
            failures.append((name, exc))
    if not any(complete(item) for item in options):
        if failures:
            priority = {"retry": 0, "deferred": 1, "restricted": 2, "missing": 3}
            # When several routes are cooling down, wake at the first
            # available site. PublicPages enforces each remaining deadline.
            name, error = min(
                failures,
                key=lambda pair: (
                    priority.get(stats.failure(pair[1])[0], 4),
                    getattr(pair[1], "remaining", 0),
                ),
            )
            if isinstance(error, stats.CoolingDown):
                trace.append(name)
            raise error
        if reason:
            return None, reason, []
    # Provider IDs are independent. Require text or an explicit reference,
    # and use the normal ambiguity checks before saving any new feed.
    usable = [item for item in options if complete(item)]
    if not usable:
        reason = (
            "No longer description available"
            if options
            else (
                "No matching structured job posting"
                if stats.PUBLIC in trace
                else "No matching employer posting"
            )
        )
        return None, reason, []
    donor, reason = select(ad, usable)
    return donor, reason, usable[:4]
