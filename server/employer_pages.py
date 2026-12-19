# Resolve a small set of public employer indexes into complete job postings. Only
# approved origins in this file and public_sources can receive requests.
import json
import re
import time
from datetime import date
from threading import Lock
from urllib.parse import unquote, urlsplit
from urllib.robotparser import RobotFileParser
from xml.etree import ElementTree

import httpx
from bs4 import BeautifulSoup

from .enrichment import US, choose, place, reference, role
from .enrichment_stats import CoolingDown, Restricted, cooldown
from .feeds import complete_text
from .jobs import key

SITES = {
    "mvtransportation": ("careers.mvtransit.com", "/sitemap.xml", r"/[\w-]+/job/[\w-]+"),
    "sedgwick": (
        "sedgwick.wd1.myworkdayjobs.com",
        "/Sedgwick/siteMap.xml",
        r"/Sedgwick/job/[^/]+/[^/]+",
    ),
    "leidos": ("careers.leidos.com", "/sitemap.xml", r"/job/[^/]+/[^/]+/\d+/\d+"),
}
# Public Workday tenants publish the same job sitemap structure as Sedgwick.
# Keep hosts and career site names fixed. Never use a listing URL as a fetch target.
for employer, (host, site) in {
    "capitalone": ("capitalone.wd12.myworkdayjobs.com", "Capital_One"),
    "mastercard": ("mastercard.wd1.myworkdayjobs.com", "CorporateCareers"),
    "walmart": ("walmart.wd5.myworkdayjobs.com", "WalmartExternal"),
    "boeing": ("boeing.wd1.myworkdayjobs.com", "EXTERNAL_CAREERS"),
    "rtx": ("globalhr.wd5.myworkdayjobs.com", "REC_RTX_External_Career_Site"),
}.items():
    SITES[employer] = (host, f"/{site}/siteMap.xml", rf"/{site}/job/[^/]+/[^/]+")
AGENT = "JobForge/1.26"
DAY = 86400


class Interrupted(Exception):
    """A pause or shutdown leaves the current job eligible for the next run."""


class PublicPages:
    # A single worker owns this bounded cache. Share indexes and pages across repeated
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
        # serialized reader shared between the queue's three worker threads.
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

    def lookup(self, ad):
        company, title = role(ad)
        host, index, pattern = SITES[company]
        robots = RobotFileParser()
        robots.parse(self.read(host, "/robots.txt").splitlines())
        delay = max(2, robots.crawl_delay(AGENT) or 0)
        if delay > 30:
            raise Restricted("Source requires longer delay")

        def fetch(path):
            if not robots.can_fetch(AGENT, "https://" + host + path):
                raise Restricted("Restricted path")
            return self.read(host, path, delay)

        # Follow only MV's named job sitemap. Ignore alternate locales, tracking
        # parameters, arbitrary child indexes and foreign URLs inside XML.
        def paths(path):
            xml = fetch(path)
            if "<!" in xml:
                raise ValueError("Unexpected markup")
            root = ElementTree.fromstring(xml)
            for node in root.findall("./*/{*}loc"):
                url = urlsplit(node.text or "")
                if (
                    url.scheme == "https"
                    and url.netloc == host
                    and not url.query
                    and not url.fragment
                    and re.fullmatch(r"/[a-zA-Z0-9_./%~-]+", url.path)
                    and not re.search(r"\.\.|%2e|%2f|%5c", url.path, re.I)
                ):
                    yield url.path

        listing = list(paths(index))
        if company == "mvtransportation":
            child = next(
                (p for p in listing if re.fullmatch(r"/sitemap-[a-zA-Z0-9]+-en.xml", p)), None
            )
            if not child:
                raise ValueError("Missing job index")
            listing = list(paths(child))
        # Filter locally before requesting detail pages. A broad title with many
        # openings is unsafe to resolve by taking the first search result.
        terms = set(tokens(title))
        candidates = []
        for path in set(listing):
            if not re.fullmatch(pattern, path):
                continue
            slug = path.split("/")[{"leidos": 3, "mvtransportation": 1}.get(company, -1)]
            if terms and terms.issubset(tokens(unquote(slug))):
                candidates.append(path)
        if len(candidates) > 4:
            return None, "Multiple employer postings match this title.", []
        postings = []
        for path in sorted(candidates):
            item = extract(company, fetch(path))
            if item and tokens(item["title"]) == tokens(title):
                postings.append(dict(item, url="https://" + host + path))
        donor, reason = select(ad, postings)
        # A rewritten excerpt or nearby city may prevent automatic matching.
        # Keep complete alternatives for explicit review without changing scores.
        options = [
            p
            for p in postings
            if p["locations"]
            and len(ad["description"]) + 80 < len(p["description"]) < 48000
            and not p["description"].endswith(("...", "…"))
        ]
        return donor, reason, options


def tokens(title):
    # Treat common IT abbreviations consistently while preserving C++ and C#.
    title = re.sub(
        r"\binformation technology\b", "it", title.lower().replace("-", " ").replace("_", " ")
    )
    return re.findall(r"[\w+#]+", re.sub(r"\bsr\b", "senior", title.replace("_", " ")))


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


def select(ad, postings):
    # Require corroboration beyond the title. Never pick between two requisitions
    # using identical boilerplate, or use an unrelated city as a substitute.
    city, state = place(ad)
    possible = []
    for item in postings:
        for location in item["locations"]:
            candidate = dict(item, location=location, country="US")
            town, region = place(candidate)
            if city and city == town and region and (not state or state == region):
                possible.append(candidate)
                break
    if len(possible) == 1:
        # Adzuna's requisition field is a provider ID. Only a reference present
        # in the excerpt or substantial text overlap can corroborate this match.
        ref = reference(ad)
        code = key(possible[0].get("requisition", ""))
        if ref and code and ref != code:
            return None, "The employer requisition differs from the excerpt."
        donor, _ = choose(dict(ad, requisition=""), possible, [])
        if donor:
            return donor, ""
    return None, (
        "Could not confirm a unique location and matching text or requisition."
        if postings
        else "No matching title in the public employer index."
    )
