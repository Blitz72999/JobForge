# Recover a single saved posting from its approved page, never a search result list.

import json
import re
import time
from datetime import date
from types import SimpleNamespace
from urllib.parse import urlsplit
from urllib.robotparser import RobotFileParser

import httpx
from bs4 import BeautifulSoup
from fastapi import HTTPException
from pydantic import Field
from sqlalchemy import text

from . import description_quality, job_management, legacy_fields
from .db import Record, Session, add, audit, get, latest, now
from .employer_pages import AGENT, PublicPages, role
from .feeds import complete_text
from .profile import Input
from .workflow import mutex

# Only these public paths can be fetched by the desktop. No user-provided
# host, query, redirect or browser session is forwarded to the HTTP client.
PUBLIC = {
    "jobleads.com": r"/[a-z]{2}/job/[\w-]+--[a-f0-9]{20,}",
    "talents.vaia.com": r"/companies/(?:[\w-]+/){1,3}[\w-]+-\d+",
    "bebee.com": r"/[a-z]{2}/jobs/[\w-]{10,}",
    "newyorkprofessionalgroup.com": r"/careers/[\w-]{8,}",
    "southcarolinaprofessionalgroup.com": r"/careers/[\w-]{8,}",
}


class Page(Input):
    url: str = Field(max_length=2048)


class Capture(Page):
    title: str = Field(max_length=350)
    company: str = Field(default="", max_length=250)
    description: str = Field(max_length=48000)


def identity(url):
    # Match a stable job path, ignoring tracking parameters. LinkedIn often
    # drops the title slug after navigation. Never match a generic apply form.
    try:
        u = urlsplit(url)
        if (
            u.scheme != "https"
            or not u.hostname
            or u.username
            or u.password
            or u.port not in (None, 443)
        ):
            return None
        host = u.hostname.removeprefix("www.")
        path = u.path.rstrip("/")
        if host == "linkedin.com":
            found = re.fullmatch(r"/jobs/view/(?:[^/]*-)?(\d+)", path)
            return (host, found[1]) if found else None
        if host in PUBLIC:
            return (host, path) if re.fullmatch(PUBLIC[host], path, re.ASCII) else None
        if re.search(
            r"/(?:job|jobs|careers|positions|postings|job-detail)/", path, re.I
        ) and re.search(r"\d{4,}", path):
            return host, path
        if host in {"jobs.lever.co", "jobs.ashbyhq.com"} and re.fullmatch(
            r"/[\w-]+/[a-f0-9-]{36}", path
        ):
            return host, path
    except ValueError:
        pass
    return None


def eligible(j):
    return (
        not j.get("manualEntry")
        and not j.get("submitted")
        and not j.get("applied")
        and j.get("sector") != "Federal"
        and j.get("status") in ("Discovered", "Shortlisted", "Preparing", "Ready for review")
        and not (job_management.corrected(j) & {"description", "title", "company", "url", "source"})
        and bool(description_quality.issue(j))
    )


def can_check(j):
    ident = identity(j.get("url", ""))
    return bool(ident and ident[0] in PUBLIC and eligible(j))


def target(db, url):
    # Look up a narrow path fragment in SQLite, then compare exact identities.
    # Refuse all ambiguous matches, even when one of the copies is protected.
    ident = identity(url)
    if not ident:
        return None
    ids = db.scalars(
        text("SELECT id FROM records WHERE kind='job' AND instr(body,:marker)>0"),
        {"marker": ident[1]},
    )
    match = None
    for i in ids:
        row = db.get(Record, i)
        if identity(row.body.get("url", "")) == ident:
            if match is not None or not eligible(row.body):
                return None
            match = row
    return match


def apply(db, row, page, method):
    # Require a genuine improvement, a usable description and corroborating
    # title or opening text. Keep user-corrected fields and document history.
    j = row.body
    body = page.description.strip()
    old = j.get("description", "")
    if (
        not eligible(j)
        or identity(j.get("url", "")) != identity(page.url)
        or not identity(page.url)
    ):
        return False
    if len(body) < max(260, len(old) + 80) or description_quality.issue(
        dict(j, description=body, fullDescription=True)
    ):
        return False
    org, title = role(j)
    other, new_title = role(page.model_dump())
    overlap = " ".join(old.casefold().split())[:110]
    same_intro = len(overlap) >= 70 and overlap in " ".join(body.casefold().split())
    if (other and org != other) or (not same_intro and (not new_title or new_title != title)):
        return False
    if not (other or same_intro) and identity(page.url)[0] == "linkedin.com":
        return False
    if re.search(
        r"(?i)\b(?:sign in to (?:view|continue)|verify you are human|application submitted|access denied|no longer accepting applications)\b",
        body,
    ):
        return False
    try:
        changes = job_management.reparse(j, body)
    except ValueError:
        return False
    # A separate qualifications list often follows the indexed summary.
    # Preserve structured feed highlights and add only new lines. Never
    # override an explicit correction, even when the user cleared a field.
    parsed = SimpleNamespace(description=body, required="", preferred="")
    legacy_fields.qualifications(parsed)
    for key in ("required", "preferred"):
        if key in job_management.corrected(j):
            continue
        original = changes.get(key, j.get(key, ""))
        lines = (original + "\n" + getattr(parsed, key)).strip().splitlines()
        changes[key] = "\n".join(dict.fromkeys(lines))[:4000]
    row.body = {
        **j,
        **changes,
        "manualFields": sorted(job_management.corrected(j)),
        "firstDescription": j.get("firstDescription", old),
        "descriptionSource": method,
        "recoveredAt": now(),
        "fullDescription": True,
    }
    audit(db, f"Updated job {row.id} from {method}. Review the new match and any earlier drafts.")
    return True


def save(page, method, expected=None):
    # Page loads can outlive a user edit, deletion, or feed refresh. Recheck
    # under the write lock and keep the network request outside the transaction.
    with mutex, Session.begin() as db:
        db.connection().exec_driver_sql("BEGIN IMMEDIATE")
        row = target(db, page.url)
        if row is None or (expected is not None and row.id != expected):
            return False
        return apply(db, row, page, method)


def parse_public(url, html):
    # Restrict visible fallbacks to the job column. Never append a form,
    # navigation, recommended roles, or another posting's structured data.
    soup = BeautifulSoup(html, "html.parser")
    posts = []
    for tag in soup.select('script[type="application/ld+json"]'):
        try:
            data = json.loads(tag.get_text())
        except (ValueError, RecursionError):
            continue
        items = data if isinstance(data, list) else [data]
        for item in items:
            if not isinstance(item, dict):
                continue
            nested = item.get("@graph", [])
            for node in [item, *(nested if isinstance(nested, list) else [])]:
                if isinstance(node, dict) and node.get("@type") == "JobPosting":
                    posts.append(node)
    if len(posts) > 1:
        return None
    post = posts[0] if posts else {}
    if post.get("url") and identity(str(post["url"])) != identity(url):
        return None
    if (
        post.get("validThrough")
        and date.fromisoformat(str(post["validThrough"])[:10]) < date.today()
    ):
        return None
    for tag in soup.select(
        "script,style,form,button,input,select,textarea,nav,footer,aside,[hidden],[aria-hidden=true],[contenteditable],.related-jobs"
    ):
        tag.decompose()
    roots = soup.select(
        "[itemprop=description],.job-description,#job-description,[data-testid=job-description]"
    )
    top = [
        node
        for node in roots
        if not any(parent is other for parent in node.parents for other in roots)
    ]
    if len(top) > 1:
        return None
    root = top[0] if top else None
    heading = soup.select_one("h1")
    org = post.get("hiringOrganization") or {}
    sections = [
        (label, post.get(field))
        for label, field in (
            ("Responsibilities", "responsibilities"),
            ("Qualifications", "qualifications"),
            ("Skills", "skills"),
            ("Experience", "experienceRequirements"),
            ("Education", "educationRequirements"),
        )
    ]
    # Professional Group publishes skills and duties as siblings of the
    # introduction. Stop at each new heading rather than reading the page.
    labels = soup.find_all(["h2", "h3", "h4"], string=re.compile(r"^\s*Description\s*:?\s*$", re.I))
    if len(labels) > 1:
        return None
    scope = labels[0].parent if labels else root.parent if root else None
    if scope:
        for label in scope.find_all(["h2", "h3", "h4"], recursive=False):
            name = label.get_text(" ", strip=True).rstrip(": ").strip()
            if not re.fullmatch(
                r"(?:(?:Job|Desired|Minimum|Preferred|Required|Basic|Key) )?(?:Description|Skills|Responsibilities|Duties|Requirements|Qualifications|Experience|Education|Benefits)",
                name,
                re.I,
            ):
                continue
            parts = []
            for part in label.find_next_siblings(limit=80):
                if part.name not in ("div", "p", "ul", "ol", "li", "span") or part.select_one(
                    "h1,h2,h3,h4"
                ):
                    break
                parts.append(str(part))
            sections.append((name, parts))
    # Visible text can be longer than the indexed description. Use one
    # base and add separate structured fields without duplicating the intro.
    choices = [complete_text(post.get("description"), sections)]
    if root:
        choices.append(complete_text(str(root), sections))
    return Capture(
        url=url,
        company=org.get("name", "") if isinstance(org, dict) else "",
        title=post.get("title") or (heading.get_text(" ", strip=True) if heading else ""),
        description=max(choices, key=len),
    )


def remember_block(host, until, reason="Source cooldown"):
    # Keep cooldowns across restarts without scheduling any background work.
    with mutex, Session.begin() as db:
        blocks = latest(db, "description_cooldowns")
        add(db, "description_cooldowns", {**blocks, host: until})


pages = PublicPages(lambda delay: time.sleep(delay), remember_block)


def check_public(id):
    with Session() as db:
        row = get(db, "job", id)
        url = row.body.get("url", "")
        if not can_check(row.body):
            raise HTTPException(
                409, "Open this posting in Firefox or review its saved description."
            )
        if target(db, url) is not row:
            raise HTTPException(
                409, "Multiple records share this posting. Review the original page."
            )
        host = urlsplit(url).hostname
        if latest(db, "description_cooldowns").get(host, 0) > time.time():
            raise HTTPException(409, "The site is cooling down. Try later.")
    try:
        rules = RobotFileParser()
        policy = pages.read(host, "/robots.txt")
        if policy.lstrip().startswith("<"):
            raise ValueError("Site rules unavailable")
        rules.parse(policy.splitlines())
        path = urlsplit(url).path
        delay = max(2, rules.crawl_delay(AGENT) or 0)
        rate = rules.request_rate(AGENT)
        if rate:
            delay = max(delay, rate.seconds / max(1, rate.requests))
        if delay > 30 or not rules.can_fetch(AGENT, "https://" + host + path):
            raise HTTPException(409, "Site rules prevent this check. Review the original posting.")
        # PublicPages applies the delay of the previous response. Honor a
        # longer delay from robots on the very first listing request too.
        if delay > 2:
            time.sleep(delay)
        page = parse_public(url, pages.read(host, path, delay))
    except (httpx.HTTPError, ValueError, TypeError, RecursionError):
        raise HTTPException(
            409, "Public text unavailable. Open the posting in Firefox to review it."
        ) from None
    if not page or not save(page, "Public posting", id):
        raise HTTPException(
            409, "Could not verify a fuller description. Your saved listing is unchanged."
        )
    return {"updated": True}
