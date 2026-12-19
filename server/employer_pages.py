# HTTP reader shared by desktop public posting checks. The caller supplies a
# verified origin and path. No background worker or employer crawl is started.
import json
import re
import time
from datetime import date
from email.utils import parsedate_to_datetime
from threading import Lock

import httpx
from bs4 import BeautifulSoup

from .feeds import complete_text
from .jobs import key

US = {"us", "usa", "unitedstates", "unitedstatesofamerica"}


def role(j):
    company = re.sub(
        r"\b(?:incorporated|inc|llc|ltd|corp(?:oration)?)\.?$", "", j["company"], flags=re.I
    )
    # Normalize common spelling differences without dropping seniority,
    # clearance, location qualifiers or distinct programming languages.
    title = j["title"].casefold()
    for pattern, replacement in (
        (r"\bsr\b", "senior"),
        (r"\bjr\b", "junior"),
        (r"\bcyber[ -]security\b", "cybersecurity"),
        (r"\binformation technology\b", "it"),
        (r"\bhelp[ -]desk\b", "helpdesk"),
        (r"\bsysadmin\b", "systems administrator"),
        (r"\btech(?:nical)? support\b", "technical support"),
        (r"\binfo(?:rmation)?[ -]?sec(?:urity)?\b", "information security"),
        (r"\bsite reliability engineer\b", "sre"),
    ):
        title = re.sub(pattern, replacement, title)
    title = re.sub(r"\b(?:remote|hybrid|on[ -]?site)\W*$", "", title)
    # Keep language markers so C, C++ and C# are distinct roles.
    return key(company), " ".join(re.findall(r"[\w+#]+", title))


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


AGENT = "JobForge/1.26"
DAY = 86400


class Interrupted(Exception):
    """A pause or shutdown leaves the current job eligible for the next run."""


class PublicPages:
    # Use a bounded cache to share publicly available text across repeated
    # titles, including failed requests, without writing downloaded pages to disk.
    def __init__(self, stopped, remember=None):
        self.stopped = stopped
        self.remember = remember
        self.hosts = {}
        self.lock = Lock()
        self.cache = {}
        self.next_request = 0
        self.blocked = {}

    def read(self, host, path, delay=2):
        # Isolate pacing, cache and cooldowns by host. Each host has one
        # serialized reader shared between concurrent checks.
        with self.lock:
            if host not in self.hosts:
                reader = PublicPages(self.stopped, self.remember)
                reader.blocked = self.blocked
                self.hosts[host] = reader
            reader = self.hosts[host]
        with reader.lock:
            return reader._read(host, path, delay)

    def _read(self, host, path, delay):
        url = "https://" + host + path
        now = time.monotonic()
        if self.stopped(0):
            raise Interrupted
        if self.blocked.get(host, 0) > now:
            raise CoolingDown(self.blocked[host] - now)
        if url in self.cache and self.cache[url][0] > now:
            return self.cache[url][1]
        if self.stopped(max(0, self.next_request - now)):
            raise Interrupted
        now = time.monotonic()
        # Ashby returns one complete board with every description. Permit
        # a bounded larger response only on its fixed public board endpoint.
        limit = (
            16 if host == "api.ashbyhq.com" and path.startswith("/posting-api/job-board/") else 5
        )
        try:
            with httpx.stream(
                "GET", url, headers={"User-Agent": AGENT}, timeout=8, follow_redirects=False
            ) as response:
                response.raise_for_status()
                body = bytearray()
                for chunk in response.iter_bytes():
                    if self.stopped(0):
                        raise Interrupted
                    if len(body) + len(chunk) > limit * 1_000_000:
                        raise ValueError(f"Response exceeded {limit} MB")
                    if time.monotonic() - now > 35:
                        raise httpx.ReadTimeout("Response exceeded 35 seconds")
                    body.extend(chunk)
            text = body.decode("utf-8-sig")
        except httpx.HTTPStatusError as exc:
            # A closed job or a redirect is specific to that path. Back off
            # the whole domain for access limits and server failures only.
            code = exc.response.status_code
            if code in (401, 403, 429) or code >= 500:
                delay_seconds = cooldown(exc.response)
                self.blocked[host] = time.monotonic() + delay_seconds
                if self.remember:
                    self.remember(host, time.time() + delay_seconds, f"HTTP {code}")
            raise
        except (httpx.HTTPError, ValueError) as exc:
            # Persist a bounded diagnostic without request URLs or body data.
            reason = (
                "Request timed out"
                if isinstance(exc, httpx.TimeoutException)
                else "Network connection failed"
                if isinstance(exc, httpx.HTTPError)
                else "Invalid text encoding"
                if isinstance(exc, UnicodeError)
                else f"Response exceeded {limit} MB"
            )
            # A large board says nothing about another employer on this host.
            if limit == 16 and isinstance(exc, ValueError) and not isinstance(exc, UnicodeError):
                raise
            self.blocked[host] = time.monotonic() + 3600
            if self.remember:
                self.remember(host, time.time() + 3600, reason)
            raise
        finally:
            self.next_request = time.monotonic() + delay
        while self.cache and (
            len(self.cache) >= 64
            or sum(len(x[1]) for x in self.cache.values()) + len(text) > 18_000_000
        ):
            self.cache.pop(next(iter(self.cache)))
        self.cache[url] = (now + (DAY if path.endswith((".txt", ".xml")) else 21600), text)
        return text


def visible_sections(soup):
    # Only attach visible sections from a single posting container. Shared
    # pages, application forms, footers and related jobs are not evidence.
    roots = soup.select('[itemtype$="/JobPosting"], .job-description, [itemprop="description"]')
    if not roots:
        return []
    root = roots[0]
    if any(root not in x.parents for x in roots[1:]):
        return []
    if root.get("itemprop") == "description" and root.parent.name in (
        "article",
        "main",
        "section",
        "div",
    ):
        root = root.parent
    sections = []
    for h in root.select("h2,h3,h4,h5,h6"):
        name = h.get_text(" ", strip=True).rstrip(" :")
        if not re.fullmatch(
            r"(?:(?:key|primary|job|preferred|desired|required|basic|minimum|technical) )?(?:responsibilities|duties|skills|qualifications|requirements|experience|education|benefits)",
            name,
            re.I,
        ):
            continue
        if h.find_parent(["aside", "form", "nav", "footer"]):
            continue
        values = []
        for tag in h.find_next_siblings():
            if tag.name not in ("p", "ul", "ol", "div", "section") or tag.select_one(
                "form,input,textarea,button,select,h1,h2,h3,h4,h5,h6,aside,footer,nav"
            ):
                break
            if not tag.has_attr("hidden") and tag.get("aria-hidden") != "true":
                values.append(str(tag))
        sections.append((name, values))
    return sections


def extract(company, html):
    # Parse public JobPosting data only. Leidos publishes its description and
    # requisition in dedicated visible elements rather than a JSON-LD block.
    soup = BeautifulSoup(html, "html.parser")
    if company == "leidos":

        def field(selector):
            node = soup.select_one(".job-description " + selector)
            return node.get_text(" ", strip=True) if node else ""

        body = soup.select_one(".job-description .ats-description")
        if body:
            return dict(
                title=field(".job-description__heading"),
                locations=[field(".job-detail-location")],
                description=complete_text(str(body), visible_sections(soup)),
                requisition=field(".job-detail-job-id"),
            )
        return None
    for tag in soup.select('script[type="application/ld+json"]'):
        try:
            data = json.loads(tag.get_text())
        except ValueError:
            continue
        for job in (
            data
            if isinstance(data, list)
            else (data.get("@graph", [data]) if isinstance(data, dict) else [])
        ):
            if not isinstance(job, dict) or job.get("@type") != "JobPosting":
                continue
            org = job.get("hiringOrganization")
            if not isinstance(org, dict) or not isinstance(org.get("name"), str):
                continue
            name = role({"company": org["name"], "title": ""})[0]
            if name not in {
                company,
                company + "inc",
                "sedgwickclaimsmanagementservices" if company == "sedgwick" else company,
            }:
                continue
            if (
                job.get("validThrough")
                and date.fromisoformat(job["validThrough"][:10]) < date.today()
            ):
                continue
            places = job.get("jobLocation", [])
            locations = []
            for site in places if isinstance(places, list) else [places]:
                addr = site["address"]
                country = addr.get("addressCountry", "")
                if isinstance(country, dict):
                    country = country.get("name", "")
                if not isinstance(country, str) or key(country) not in US:
                    continue
                city = addr.get("addressLocality", "").split(" - ")[0]
                state = addr.get("addressRegion", "")
                locations.append(city + ", " + state if state else city)
            identifier = job.get("identifier")
            ref = identifier.get("value") if isinstance(identifier, dict) else identifier
            return dict(
                title=job["title"],
                original=job.get("url") if isinstance(job.get("url"), str) else "",
                description=complete_text(
                    job.get("description"),
                    [
                        ("Responsibilities", job.get("responsibilities")),
                        ("Qualifications", job.get("qualifications")),
                        ("Required skills", job.get("skills")),
                        ("Experience", job.get("experienceRequirements")),
                        ("Education", job.get("educationRequirements")),
                        ("Benefits", job.get("jobBenefits")),
                        *visible_sections(soup),
                    ],
                ),
                locations=locations,
                requisition=str(ref or ""),
            )
    return None
