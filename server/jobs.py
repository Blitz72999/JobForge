# Defines the common settings and posting schemas. Discovery writes normalized jobs here and
# the state endpoint reads them back through match().
import functools
import json
import math
import re
from datetime import datetime
from pathlib import Path
from typing import Annotated, Literal
from urllib.parse import urlsplit

from pydantic import Field, PrivateAttr, model_validator

from . import adzuna_fields, description_quality, fit, openings
from .db import add, audit, rows
from .profile import Input
from .qualifications import (
    experience_line,
    identity,
    required_rows,
    requirements,
    scored_requirement,
    verification_flags,
)
from .skills import detect, listed

STATUSES = [
    "Discovered",
    "Shortlisted",
    "Preparing",
    "Ready for review",
    "Applied",
    "Interviewing",
    "Assessment",
    "Offer",
    "Rejected",
    "Withdrawn",
    "Archived",
]
ROLES = "Systems Administrator, IT Administrator, IT Support Engineer, Desktop Support Engineer, IT Operations Analyst, SOC Analyst, Cybersecurity Analyst, Security Analyst, Vulnerability Analyst, Security Operations Analyst, Network Administrator, IT Automation Engineer, Federal IT Specialist"
WEIGHTS = {
    "Required": 30,
    "Preferred": 5,
    "Skills": 25,
    "Experience": 15,
    "Education": 10,
    "Salary": 8,
    "Location": 7,
}


STATE_NAMES = json.loads(Path(__file__).with_name("states.json").read_text(encoding="utf8"))
IT_SERIES = json.loads(Path(__file__).with_name("series.json").read_text(encoding="utf8"))
BOARD_NAMES = json.loads(Path(__file__).with_name("boards.json").read_text(encoding="utf8"))
STARTER_BOARDS = "\n".join(BOARD_NAMES)
OLD_BOARDS = {key for key in BOARD_NAMES if key.startswith("Greenhouse ")}


# Preserve exact integer values when limits round-trip through the web UI.
CreditLimit = Annotated[int, Field(ge=0, le=2**53 - 1)]


IT_TOPICS = "cybersecurity\nIT operations\nIT service desk\nnetwork engineer\npenetration tester\nsecurity engineer\nsecurity operations analyst\nsystems administrator"
AdzunaLimits = tuple[CreditLimit, CreditLimit, CreditLimit, CreditLimit]


# These defaults also cover older settings records. Keep validation consistent with the
# controls in Editors.tsx.
class Settings(Input):
    pausedFeeds: list[Literal["Greenhouse", "Lever", "Ashby", "SmartRecruiters", "USAJOBS"]] = (
        Field(default_factory=list)
    )
    JSearch: bool = False
    Adzuna: bool = False
    scheduleApis: bool = False
    apiQuery: str = Field("information technology", min_length=1, max_length=150)
    homeState: str = ""
    locationAsked: bool = False
    apiLocation: str = Field("", max_length=150)
    singleApiRequest: bool = True
    JSearchExpanded: bool = False
    # Expanded runs have a daily budget and a separate cap per HTTP call.
    JSearchBatchPages: int = Field(20, ge=1, le=20)
    JSearchTopics: str = Field(IT_TOPICS, max_length=2000)
    AdzunaTopics: str = Field(IT_TOPICS, max_length=2000)
    AdzunaExpanded: bool = False
    AdzunaRecentFirst: bool = False
    AdzunaHistoryReserve: int = Field(0, ge=0, le=20)
    JSearchRecentFirst: bool = True
    JSearchHistoryReserve: int = Field(0, ge=0, le=20)
    JSearchPages: int = Field(5, ge=1, le=20)
    AdzunaPageSize: int = Field(50, ge=1, le=500)
    AdzunaPages: int = Field(5, ge=1, le=20)
    JSearchDaily: CreditLimit = 5
    JSearchPeriod: CreditLimit = 180
    JSearchCustomLimits: tuple[CreditLimit, CreditLimit] | None = None
    AdzunaPlan: Literal["Free", "Access", "Pro", "Custom"] = "Custom"
    AdzunaDaily: CreditLimit = 5
    AdzunaPeriod: CreditLimit = 180
    AdzunaWeek: CreditLimit = 2000
    AdzunaMinute: CreditLimit = 50
    AdzunaCustomLimits: AdzunaLimits | None = None
    AdzunaProLimits: AdzunaLimits | None = None
    # User-entered monthly amounts are estimates in the selected currency.
    JSearchCost: float = Field(0, ge=0, le=100000)
    AdzunaCost: float = Field(0, ge=0, le=100000)
    JSearchCurrency: Literal["USD", "GBP", "EUR"] = "USD"
    AdzunaCurrency: Literal["USD", "GBP", "EUR"] = "GBP"
    jobNotifications: bool = True
    notifyPrivate: bool = True
    notifyFederal: bool = True
    autoCleanup: bool = True
    hidePossible: bool = False
    possibleDays: int = Field(30, ge=1, le=3650)
    retentionDays: int = Field(30, ge=1, le=3650)
    autoFeeds: bool = True
    roles: str = ROLES
    base: str = "Peekskill, NY"
    radius: int = Field(35, ge=0, le=3000)
    extras: str = (
        "New York City, NYC, Manhattan, Brooklyn, Queens, Bronx, Staten Island, New York NY"
    )
    remote: bool = True
    minimum: int = Field(50000, ge=0)
    levels: str = "Junior, Mid-level"
    employment: str = "Full-time"
    # Autonomy remains the master switch. These settings also apply after
    # editing a profile or enriching a posting outside scheduled discovery.
    autoPrepare: bool = True
    prepareLimit: int = Field(10, ge=1, le=1000)
    prepareMode: Literal["Conservative", "Balanced", "Aggressive"] = "Balanced"
    prepareUS: bool = True
    prepareHideClearance: bool = True
    threshold: int = Field(75, ge=0, le=100)
    weights: dict[str, int] = WEIGHTS
    autonomy: Literal["Manual", "Assisted", "Semi-autonomous", "Advanced assisted"] = "Assisted"
    boardVersion: int = 2
    boards: str = STARTER_BOARDS
    interval: int = Field(12, ge=1, le=168)
    advancedReview: bool = True
    letterTone: Literal[
        "Automatic",
        "Professional",
        "Conversational",
        "Confident",
        "Technical",
        "Formal federal",
        "Concise",
    ] = "Automatic"
    model: str = ""
    temperature: float = Field(0.1, ge=0, le=1)
    context: int = Field(4096, ge=2048, le=16384)

    @model_validator(mode="after")
    def validate_settings(self):
        if (
            self.weights.keys() != WEIGHTS.keys()
            or not all(0 <= w <= 100 for w in self.weights.values())
            or not sum(self.weights.values())
        ):
            raise ValueError("Invalid weights")
        for name in ("JSearch", "Adzuna"):
            topics = [x for x in getattr(self, name + "Topics").splitlines() if x.strip()]
            if len(topics) > 12 or any(len(x) > 150 for x in topics):
                raise ValueError(f"Use up to 12 {name} topics of 150 characters each")
        if self.AdzunaPlan in {"Free", "Access"}:
            trial = self.AdzunaPlan == "Free"
            self.AdzunaDaily, self.AdzunaPeriod = (5, 25) if trial else (160, 5000)
            self.AdzunaWeek, self.AdzunaMinute = (25, 5) if trial else (2000, 50)
        if self.homeState and self.homeState not in STATE_NAMES:
            raise ValueError("Choose a US state")
        if len(self.boards.splitlines()) > 20:
            raise ValueError("Max 20 feeds")
        if "cloud" in self.model.lower():
            raise ValueError("Local models only")
        return self


# Represents data about the posting. Application state such as bookmarks, notes and drafts is
# attached when the job is ingested.
class Job(Input):
    _search_term: str = PrivateAttr(default="")
    _board_hints: str = PrivateAttr(default="")
    _provided: set[str] = PrivateAttr(default_factory=set)
    country: str = ""
    sector: Literal["", "Private", "Federal"] = ""
    schedule: str = ""
    appointment: str = ""
    travel: str = ""
    relocation: str = ""
    telework: str = ""
    category: str = ""
    level: str = ""
    title: str = Field(min_length=1, max_length=250)
    company: str = Field(min_length=1, max_length=200)
    location: str = ""
    salary: str = ""
    mode: str = ""
    employment: str = ""
    experience: str = ""
    education: str = ""
    required: str = ""
    preferred: str = ""
    skills: str = ""
    description: str = ""
    posted: str = ""
    deadline: str = ""
    url: str = ""
    requisition: str = ""
    source: str = "Manual"
    clearance: str = ""
    citizenship: str = ""
    series: str = ""
    grade: str = ""
    specialized: str = ""
    eligibility: str = ""
    substitution: str = ""
    assessment: str = ""
    documents: str = ""
    # Keep submission instructions separate from the qualifications scored by match().
    howToApply: str = ""

    # Fill gaps from posting text while remembering which fields came from the provider. Later
    # reviews use that distinction to avoid overwriting reliable data.
    @model_validator(mode="after")
    def normalize(self):
        self._provided = {k for k in self.model_fields_set if getattr(self, k)}
        if self.url:
            u = urlsplit(self.url)
            if (
                u.scheme not in ("http", "https")
                or not u.hostname
                or u.username
                or "\\" in self.url
                or any(c.isspace() for c in self.url)
            ):
                raise ValueError("Invalid application URL")
            if self.source == "Manual":
                self.source = next(
                    (
                        s
                        for s in [
                            "LinkedIn",
                            "Indeed",
                            "USAJOBS",
                            "Greenhouse",
                            "Lever",
                            "Workday",
                            "Ashby",
                            "SmartRecruiters",
                            "iCIMS",
                        ]
                        if s.lower() in u.hostname.lower()
                    ),
                    "Company",
                )
        desc = self.description
        if self.source == "Adzuna":
            adzuna_fields.enrich(self)
            adzuna_fields.qualifications(self)
            # Adzuna often puts the technology and work arrangement only in the title.
            desc = self.title + "\n" + desc
        # Federal qualifications often discuss credit for part-time service
        # or contract administration. Require a schedule or job statement.
        federal_feed = self.source == "USAJOBS"
        if federal_feed and not self.schedule:
            hours = re.search(
                r"\b(?:work schedule|schedule|this (?:position|job) is(?: a)?)\s*[:–-]?\s*(full[- ]time|part[- ]time|shift work|intermittent|job sharing|multiple schedules)\b",
                desc,
                re.I,
            )
            if hours:
                self.schedule = re.sub(
                    r"^(full|part) time", r"\1-time", hours[1].lower()
                ).capitalize()
            if not self.employment:
                self.employment = self.schedule
        if not self.mode:
            m = re.search(
                r"\b(hybrid|remote|on[- ]?site)\b(?! (?:access|support|desktop|management|control))",
                self.location + " " + desc[:1000],
                re.IGNORECASE,
            )
            if m:
                self.mode = m[0].title().replace("Onsite", "On-site")
        for k, pattern in {
            "salary": openings.PAY,
            "series": r"(?:\bseries\s*[:#-]? ?|\bGS-)(\d{4})\b",
            "employment": r"\b(?:full[- ]time|part[- ]time|contract|internship)\b",
            "requisition": r"(?:announcement|requisition|job) (?:id|number)[:# ]+([\w-]+)",
            "deadline": r"(?:deadline|closes?)[: ]+([\d/-]+)",
        }.items():
            if federal_feed and k == "employment":
                continue
            if not getattr(self, k) and (m := re.search(pattern, desc, re.IGNORECASE)):
                setattr(self, k, m[m.lastindex or 0])
        if re.fullmatch(r"\d{1,2}/\d{1,2}/\d{4}", self.deadline):
            self.deadline = datetime.strptime(self.deadline, "%m/%d/%Y").date().isoformat()
        lines = requirements(desc)
        if not self.experience:
            self.experience = "\n".join(x for x in lines if experience_line(x))[:4000]
        for k, pattern in {
            "education": "bachelor|degree|diploma",
            "required": r"required|must have|minimum qualifications|\b(?:requirements|qualifications)\s*:\s*\S|\bmust (?:be|hold|possess|know|demonstrate)\b",
            "preferred": "preferred|nice to have",
            "clearance": "clearance|top secret",
            "citizenship": "citizen",
            "specialized": "specialized experience",
            "eligibility": "hiring (path|authorit)|eligible|eligibility",
            "substitution": "substitut",
            "assessment": "assessment|questionnaire",
            "documents": "required documents|sf-50|dd-214|transcripts",
        }.items():
            if not getattr(self, k):
                setattr(
                    self,
                    k,
                    "\n".join(
                        x.strip()
                        for x in lines
                        if re.search(pattern, x, re.IGNORECASE)
                        and (k != "required" or "preferred" not in x.lower())
                    )[:4000],
                )
        text = "\n".join([self.required, self.specialized, desc, self.preferred])
        if not self.skills:
            self.skills = ", ".join(detect(text))
        if not self.schedule and self.source != "Adzuna":
            self.schedule = self.employment
        for field, pat in {
            "grade": r"\bGS[- ]?\d{1,2}\b(?:\s*(?:-|–|to|/)\s*(?:GS[- ]?)?\d{1,2}\b)?",
            "appointment": r"\b(permanent(?! (?:resident|residency))|temporary|seasonal|term(?=\s+(?:appointment|position|employment)))\b",
            "travel": r"travel(?: required)?\s*[:\-]?\s*(?:up to )?(?:\d{1,3}\s*%?\s*(?:-|–|to)\s*)?(\d{1,3}\s*%|not required|none|occasional travel)",
            "relocation": r"relocation(?: expenses)?\s*[:\-]?\s*(not authorized|authorized|yes|no)\b",
            "telework": r"telework(?: eligible)?\s*[:\-]?\s*(not eligible|eligible|yes|no|n/a)\b",
        }.items():
            if field == "appointment" and federal_feed:
                pat = r"\b(?:(?:appointment type|type of appointment|appointment)\s*[:–-]?\s*(permanent|temporary|seasonal|term|indefinite|internship|multiple appointment types)\b|(permanent|temporary|seasonal|term|indefinite)\s+(?:appointment|position|employment)\b)"
            if not getattr(self, field) and (m := re.search(pat, text, re.I)):
                setattr(self, field, m[m.lastindex or 0])
        return self


def contains(text, word):
    return bool(re.search(r"(?<!\w)" + re.escape(word) + r"(?!\w)", text, re.IGNORECASE))


def items(text):
    return [s.strip() for s in re.split("[,;\n•]", text) if s.strip()]


def key(s):
    return re.sub(r"\W", "", s.lower())


# Compare stable identifiers first where available. Cross-provider copies can have different
# URLs and requisition systems.
def same(a, b):
    if key(a["company"]) != key(b["company"]):
        return False
    if a.get("sector") and b.get("sector") and a["sector"] != b["sector"]:
        return False
    if a.get("country") and b.get("country") and a["country"].lower() != b["country"].lower():
        return False
    shared = openings.provider(a) == openings.provider(b)
    ids = bool(a["requisition"] and b["requisition"])
    if ids and shared:
        return a["requisition"].casefold() == b["requisition"].casefold()
    if a["url"] and openings.canonical_url(a["url"]) == openings.canonical_url(b["url"]):
        # Generic careers portals sometimes give every opening the same URL.
        return key(a["title"]) == key(b["title"]) and (
            not a["location"] or not b["location"] or key(a["location"]) == key(b["location"])
        )
    if key(a["title"]) != key(b["title"]) or key(a["location"]) != key(b["location"]):
        return False
    if not shared and (ids or a.get("description") or b.get("description")):
        # Two aggregators sometimes return only a title, company and city.
        # Keep the unverified secondary link for review, never borrow facts.
        sparse = {openings.provider(a), openings.provider(b)} == {"Adzuna", "JSearch"} and not (
            a.get("description") and b.get("description")
        )
        return bool(a["location"]) and (sparse or openings.shared_text(a, b))
    if shared and a["url"] and b["url"] and not ids:
        return openings.shared_text(a, b)
    return not ids


# Narrow the list of possible duplicates before invoking same(). The index only lives for the
# current import batch.
class JobIndex:
    """Narrow candidates to rows that could satisfy same(), preserving their order."""

    def __init__(self, records):
        self.buckets = {}
        self.size = 0
        for row in records:
            self.append(row)

    @staticmethod
    def keys(j):
        company = key(j["company"])
        if j["url"]:
            yield ("url", openings.canonical_url(j["url"]))
            yield ("path", company, j["url"].split("?")[0].rstrip("/").lower())
        if j["requisition"]:
            yield ("id", company, key(j["requisition"]))
        yield ("role", company, key(j["title"]), key(j["location"]))

    @staticmethod
    def group(j):
        return j["source"].split(" · ")[0] if j["requisition"] else None

    def append(self, row):
        group = self.group(row.body)
        for k in self.keys(row.body):
            self.buckets.setdefault(k, {}).setdefault(group, []).append((self.size, row))
        self.size += 1

    def candidates(self, j):
        group = self.group(j)
        found = {}
        for k in self.keys(j):
            for other, records in self.buckets.get(k, {}).items():
                # With two IDs, same() only falls back to title/location across
                # different sources. Exact URLs and matching IDs are separate keys.
                if group is not None and other is not None:
                    if k[0] == "path" or (k[0] == "role" and (group == other or not j["location"])):
                        continue
                found.update(records)
        return (found[i] for i in sorted(found))


# Return the existing row on a match. The creation flag drives import counts and prevents
# duplicate notifications.
def ingest(db, job, existing=None):
    j = job.model_dump()
    candidates = existing.candidates(j) if isinstance(existing, JobIndex) else existing
    for other in candidates if candidates is not None else rows(db, "job"):
        if same(j, other.body):
            if existing is not None:
                openings.remember(other, j)
            return other, False
    row = add(
        db,
        "job",
        dict(
            j,
            **({"boardHints": job._board_hints} if job._board_hints else {}),
            manualEntry=existing is None,
            sourceFields=sorted(job._provided),
            status="Discovered",
            saved=False,
            notes="",
            followup="",
            applied="",
            history=[],
            drafts={},
            answers=[],
        ),
    )
    if existing is not None:
        existing.append(row)
    else:
        audit(db, "Individual posting added")
    return row, True


@functools.lru_cache(1)
def atlas():
    # One local index for thousands of comparisons. Use the same first
    # ZIP per city as the browser and reject ambiguous city-only lookups.
    points, regions = {}, {}
    path = Path(__file__).parents[1] / "web" / "dist" / "locations.json"
    for zipcode, city, state, lat, lng in json.loads(path.read_text(encoding="utf8")):
        point = math.radians(lat), math.radians(lng)
        name = key(city)
        points[zipcode] = point
        points.setdefault(name + state.lower(), point)
        if regions.setdefault(name, state) != state:
            points[name] = None
        else:
            points.setdefault(name, point)
    return points


REGIONS = {name.casefold(): code for code, name in STATE_NAMES.items()}


def locality(place):
    value = re.sub(r"\b(?:hybrid|on[- ]?site|remote)\b|[()]", "", place, flags=re.I)
    value = re.sub(
        r",?\s*\b(?:United States(?: of America)?|USA|US)$", "", value.strip(), flags=re.I
    )
    value = value.strip(" ,-")
    parts = [x.strip() for x in value.split(",")]
    if len(parts) > 1:
        parts[-1] = REGIONS.get(parts[-1].casefold(), parts[-1])
    return ", ".join(parts)


@functools.lru_cache(4096)
def coords(place):
    zipcode = re.search(r"\b\d{5}\b", place)
    name = key(locality(place))
    if name in ("nyc", "newyorkcity", "newyorkcityny"):
        name = "newyorkny"
    return atlas().get(zipcode[0] if zipcode else name)


REMOTE_EXCLUSION = re.compile(
    r"\b(?:non[- ]remote|not (?:a )?remote|no remote (?:work|option|positions?)|remote (?:work )?(?:is )?(?:not allowed|not available|not permitted|not authorized)|remote job\s*:?\s*no)\b",
    re.I,
)


def nearby(j, s):
    # Only positive location evidence qualifies for recommendations. Missing
    # or ambiguous cities stay searchable without getting free location points.
    loc = j["location"]
    if j["mode"].lower() == "remote":
        return bool(s["remote"]) and not REMOTE_EXCLUSION.search(
            j.get("title", "") + " " + loc + " " + j.get("description", "")[:1200]
        )
    if not loc:
        return None
    base = locality(s["base"])
    origin = coords(base) if base else None
    extras = {key(x) for x in items(s["extras"]) if len(key(x)) > 2}
    measured = False
    for part in re.split(r"[;|•\n]", loc):
        city = locality(part)
        if not city:
            continue
        if (
            (base and key(city) == key(base))
            or key(city) in extras
            or key(city.split(",")[0]) in extras
        ):
            return True
        if (
            not base
            and s.get("homeState")
            and city.split(", ")[-1].upper()
            in (s["homeState"], STATE_NAMES[s["homeState"]].upper())
        ):
            return True
        dest = coords(city)
        if origin and dest:
            measured = True
            a, b = origin, dest
            miles = 7918 * math.asin(
                min(
                    1,
                    math.hypot(
                        math.sin((a[0] - b[0]) / 2),
                        math.sqrt(math.cos(a[0]) * math.cos(b[0])) * math.sin((a[1] - b[1]) / 2),
                    ),
                )
            )
            if miles <= s["radius"]:
                return True
    return False if measured else None


def salary(j):
    pay = openings.annual_pay(j)
    return pay["high"] if pay else None


# Classify the posting for IT discovery independently of the user's resume or recommendation
# threshold.
def it_role(j):
    if re.search(r"physical security|security guard", j["title"], re.I):
        return False
    return j.get("series") in IT_SERIES or bool(
        re.search(
            r"\b(?:IT|information (?:technology|security|systems)|cyber\w*|infosec|network\w*|systems? (?:admin\w*|engineer|specialist|analyst)|sysadmin|security (?:operations|analyst|engineer|specialist|architect|consultant|administrator|tester)|SOC|help ?desk|technical support|desktop support|service desk|end user|support engineer|pentest\w*|penetration test\w*|red team|offensive security|devsecops|devops|cloud|infrastructure|incident response|vulnerability|threat|digital forensics|computer (?:science|scientist|support)|software|identity and access|database administrator)\b",
            j["title"],
            re.I,
        )
    )


def in_scope(j, s):
    role = (
        j.get("series") in IT_SERIES
        or any(key(x) in key(j["title"]) for x in items(s["roles"]))
        or not s["roles"]
    )
    level = next(
        (
            x
            for x in ["senior", "junior", "mid-level", "director", "lead", "intern"]
            if contains(j["title"], x)
        ),
        None,
    )
    return (
        role
        and (not level or not s["levels"] or level in s["levels"].lower())
        and (
            not j["employment"]
            or not s["employment"]
            or key(j["employment"]) in key(s["employment"])
        )
        and (salary(j) is None or salary(j) >= s["minimum"])
        and nearby(j, s) is not False
    )


STOP = set(
    [
        "with",
        "have",
        "years",
        "required",
        "preferred",
        "experience",
        "minimum",
        "knowledge",
        "skills",
        "qualifications",
        "ability",
        "must",
        "working",
        "strong",
        "using",
        "work",
        "and",
        "for",
        "the",
        "are",
        "you",
        "specialized",
    ]
)


def tokens(text):
    return {
        w
        for w in re.findall(r"[\w#+.-]+", text.lower().replace(".", " "))
        if (len(w) > 2 or w.isdigit()) and w not in STOP
    }


# Measure how many terms in the requirement have evidence. The order of the arguments matters
# because the requirement sets the denominator.
def overlap(need, evidence):
    words = tokens(need)
    return len(words & tokens(evidence)) / max(1, len(words))


def evidence(p):
    return "\n".join(
        p.get(x, "")
        for x in [
            "summary",
            "skills",
            "education",
            "certifications",
            "experience",
            "projects",
            "federal",
        ]
    )


# Compare explicit skills and qualification prose separately. Renormalize weights over
# available criteria. Review flags influence the recommendation without a direct points
# penalty.
# Key the bounded process cache on the actual score inputs. Changing
# notes, bookmarks or drafts never invalidates thousands of other scores.
JOB_KEYS = "title skills required preferred specialized experience education citizenship clearance eligibility location mode sector series grade source".split()
PROFILE_KEYS = (
    "summary skills education certifications experience projects federal achievements".split()
)
POLICY_KEYS = "minimum remote extras radius base threshold homeState".split()


@functools.lru_cache(4)
def shared_roles(serialized):
    # Keep a single copy of the same employment history across cache
    # entries. Thousands of rows can reference the same verified profile.
    return serialized


def match(j, p, s):
    if not p:
        return None
    result = _cached(
        tuple(j.get(k, "") for k in JOB_KEYS),
        tuple(p.get(k, "") for k in PROFILE_KEYS),
        shared_roles(json.dumps(p.get("roles", []), sort_keys=True)),
        tuple(s[k] for k in POLICY_KEYS),
        tuple(s["weights"].items()),
        salary(j),
        fit.clock(),
        bool(j.get("fullDescription")),
        len(j.get("description", "")) >= 500,
        # Do not retain thousands of full descriptions just to distinguish
        # a negated remote-work statement from a genuine remote opening.
        bool(
            j.get("mode", "").lower() == "remote"
            and REMOTE_EXCLUSION.search(j.get("description", "")[:1200])
        ),
    )
    return description_quality.qualify(j, result, s["weights"])


def clear_scores():
    _cached.cache_clear()
    fit.inventory.cache_clear()
    fit.competencies.cache_clear()
    shared_roles.cache_clear()
    proof_index.cache_clear()


@functools.lru_cache(4)
def proof_index(profile, roles):
    p = dict(zip(PROFILE_KEYS, profile))
    proof = (evidence(p) + "\n" + p["achievements"]).casefold()
    for role in json.loads(roles):
        proof += "\n" + (role.get("title", "") + " " + role.get("description", "")).casefold()
    return proof, tokens(proof)


@functools.lru_cache(6000)
def _cached(job, profile, roles, policy, weights, maxpay, today, full, detailed, remote_excluded):
    j = dict(zip(JOB_KEYS, job))
    p = dict(zip(PROFILE_KEYS, profile))
    s = dict(zip(POLICY_KEYS, policy))
    s["weights"] = dict(weights)
    proof, proof_terms = proof_index(profile, roles)
    verified, quotes, periods = fit.inventory(
        p["skills"], p["experience"], p["projects"], p["federal"], p["achievements"], roles, today
    )
    specialties = fit.specialties(j["title"], j["required"] + "\n" + j["specialized"])
    gaps = [x for x in specialties if x.casefold() not in verified]
    needed = list(dict.fromkeys(listed(j["skills"]) + specialties))
    supported = {}
    equivalent = set()
    durations = []
    # Preferred-only technologies belong in Preferred, not in a second
    # mandatory-skills bucket. Explicit requirements still take precedence.
    preferred = set(detect(j["preferred"])) - set(detect(j["required"] + " " + j["specialized"]))
    core = [name for name in needed if name not in preferred or name in specialties]
    scores = {}
    missing = []
    seen_missing = set()
    required = required_rows(j)
    flags = verification_flags(j)
    for label in ["Required", "Preferred", "Skills", "Experience", "Education"]:
        if label == "Skills":
            reqs = core
        elif label == "Required":
            reqs = required
        else:
            reqs = requirements(j[label.lower()])
            if label == "Experience" and not reqs:
                reqs = [x for x in required if experience_line(x)]
        if label != "Skills":
            # Eligibility confirmations remain review items, outside the score.
            reqs = [
                x
                for x in reqs
                if scored_requirement(x)
                and not re.search(
                    r"\b(?:citizenship|citizen|security clearance|eligible for (?:appointment|employment)|work authorization)\b",
                    x,
                    re.I,
                )
            ]
        if not reqs:
            continue
        values = []
        for x in reqs:
            comparison = identity(x)
            if label == "Skills":
                v = int(x.casefold() in verified)
            else:
                words = tokens(comparison)
                v = 1 if comparison in proof else len(words & proof_terms) / max(1, len(words))
                tech = detect(x)
                if tech:
                    support = sum(name.casefold() in verified for name in tech) / len(tech)
                    v = max(v, support * (1 if len(words) <= 4 else 0.7))
            # Score paraphrases against the verified evidence inventory.
            # A general action cannot fill a gap in a named technology.
            parts = fit.competencies(x)
            if parts:
                proven = [name for name in parts if name.casefold() in verified]
                for name in proven:
                    supported[name] = True
                ratio = len(proven) / len(parts)
                tools = detect(x)
                if tools:
                    ratio = min(ratio, sum(t.casefold() in verified for t in tools) / len(tools))
                if label == "Skills" and ratio == 1:
                    equivalent.add(x)
                v = max(v, 0.85 * ratio)
                # A technology name by itself cannot establish all the
                # duties in a compound requirement.
                if len(parts) > 1 and len(proven) < len(parts) and comparison not in proof:
                    v = min(v, max(0.35, ratio))
            if label != "Skills":
                if (
                    label in ("Required", "Experience")
                    and not j["series"]
                    and j["sector"] != "Federal"
                    and j["source"] != "USAJOBS"
                ):
                    estimate = fit.duration(x, periods)
                    if estimate:
                        if estimate not in durations:
                            durations.append(estimate)
                        v = min(v, estimate["months"] / estimate["required"])
            values.append(v)
            if v < 0.65 and comparison not in seen_missing:
                seen_missing.add(comparison)
                missing.append(label + " · " + x)
        scores[label] = round(100 * sum(values) / len(values))
    if maxpay is not None:
        scores["Salary"] = 100 if maxpay >= s["minimum"] else 0
    near = False if remote_excluded else nearby(j, s)
    if near is not None:
        scores["Location"] = 100 if near else 0
    if (
        j.get("sector") == "Federal"
        or not j.get("sector")
        and (j["series"] or j["grade"] or j["source"] == "USAJOBS")
    ):
        flags.append(
            "Review hiring path, grade, specialized experience, deadline and agency instructions manually."
        )
    if "Required" in scores and scores["Required"] < 65:
        flags.append("Some required evidence is missing")
    weights = s["weights"]

    def average(exclude=""):
        den = sum(weights[k] for k in scores if k != exclude)
        return (
            round(sum(weights[k] * v for k, v in scores.items() if k != exclude) / den)
            if den
            else None
        )

    score = average()
    rec = "Review"
    if score is not None and any(
        k in scores for k in ("Skills", "Required", "Experience", "Education")
    ):
        if score >= s["threshold"] and not flags:
            rec = "Apply"
        elif (average("Preferred") if average("Preferred") is not None else 100) < s[
            "threshold"
        ] - 20 and score < s["threshold"]:
            rec = "Skip"
    # Generic matches (pay, proximity, shared tools) must not turn a
    # missing core specialty into a recommendation at a low threshold.
    if gaps:
        score = min(score, 25) if score is not None else None
        rec = "Skip"
    return dict(
        nearby=near is True,
        criticalGaps=gaps,
        score=score,
        scores=scores,
        missing=missing,
        flags=flags,
        recommendation=rec,
        transferable=[x for x in needed if x.casefold() in verified or x in equivalent],
        skillGaps=[x for x in needed if x.casefold() not in verified and x not in equivalent],
        evidenceLinks=[
            dict(skill=name, **quotes[name.casefold()])
            for name in dict.fromkeys([*needed, *supported])
            if name.casefold() in quotes
        ],
        durations=durations,
        confidence="Limited"
        if j["source"] == "Adzuna" and not full or not (core or required)
        else "High"
        if detailed and core and required
        else "Moderate",
        explanation="Weighted qualification and skill coverage. Unspecified criteria and eligibility checks are excluded. Confirm inferred skills and dates before applying.",
    )
