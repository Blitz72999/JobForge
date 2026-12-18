# Looks for a fuller description among postings already available locally. This path spends no
# additional search credits.
"""Compare Adzuna excerpts with local feed results, without contacting providers."""

import re
from collections import defaultdict
from datetime import date
from itertools import chain
from urllib.parse import urlsplit

from . import enrichment_stats as stats
from . import expiration
from .db import audit, latest, rows
from .job_management import corrected, reparse
from .jobs import STATE_NAMES, Settings, key

SOURCES = {"Greenhouse", "Lever", "Ashby", "SmartRecruiters", "JSearch"}
STATES = {name.casefold(): code.lower() for code, name in STATE_NAMES.items()}
US = {"us", "usa", "unitedstates", "unitedstatesofamerica"}
REFERENCE = re.compile(
    r"\b(?:job|req(?:uisition)?)[ -]*(?:id\b|number\b|no\.|#)\s*[:#-]?\s*([\w-]+)", re.I
)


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


def place(j):
    parts = [x.strip().casefold() for x in j.get("location", "").split(",") if x.strip()]
    if parts and key(parts[-1]) in US:
        parts.pop()
    if not parts:
        return "", ""
    last = re.sub(r"\s+\d{5}(-\d{4})?$", "", parts[-1])
    state = STATES.get(last, last if last.upper() in STATE_NAMES else "")
    if state:
        parts.pop()
    city = key(parts[0]) if parts else ""
    if city in {"remote", "hybrid", "nationwide", "various", "multiplelocations", "unknown"}:
        city = ""
    if city in {"manhattan", "newyorkcity", "newyork"} and state in {"ny", ""}:
        city = "newyork"
    return city, state


def reference(j):
    # Aggregator IDs are internal to each service. Only compare employer references
    # in the text for conflicts, never treat differing feed IDs as a conflict.
    for value in REFERENCE.findall(j.get("description", "")):
        if any(c.isdigit() for c in value):
            return key(value)
    return ""


def copy_key(job):
    # Only group identical excerpts for one dated, local opening with a
    # shared employer reference. Adzuna feed IDs alone cannot prove this.
    city, state = place(job)
    ref = reference(job)
    if ref and city and state and job.get("posted") and key(job.get("country") or "US") in US:
        return (role(job), city, state, ref, job["posted"], job["description"])
    return None


def overlap(short, long):
    words = re.findall(r"\w+", short.casefold())
    if len(words) < 9:
        return False
    body = " " + " ".join(re.findall(r"\w+", long.casefold())) + " "
    # An introductory sentence alone can be boilerplate across an employer's ads.
    samples = [words[i : i + 9] for i in range(0, min(len(words) - 8, 90), 9)]
    hits = sum(" " + " ".join(sample) + " " in body for sample in samples)
    return hits >= min(2, len(samples))


# Compare the candidate's identifying details and text before borrowing a description. Similar
# job titles alone can describe unrelated vacancies.
def confidence(ad, other):
    """Return 0 for incompatible, 1 for uncertain, 2–4 for matching evidence."""
    city, state = place(ad)
    town, region = place(other)
    if (city and town and city != town) or (state and region and state != region):
        return 0
    if any(j.get("country") and key(j["country"]) not in US for j in (ad, other)):
        return 0
    a, b = reference(ad), reference(other)
    if a and b and a != b:
        return 1
    right = key(other.get("requisition", ""))
    # Treat canonical job-specific links as evidence, never generic application
    # forms or paths where different openings are identified only by a query.
    link = urlsplit(ad.get("url", ""))
    other_link = urlsplit(other.get("url", ""))
    if (
        link.scheme == other_link.scheme == "https"
        and link.netloc == other_link.netloc
        and link.path == other_link.path
        and re.search(r"/[\w-]*\d[\w-]{4,}/?$", link.path)
        and not link.query
        and not other_link.query
    ):
        return 4
    # The numeric Adzuna ID and a board posting ID have independent namespaces.
    if a and a in (b, right):
        return 4
    specific = bool(city and city == town and state and state == region)
    try:
        days = abs((date.fromisoformat(ad["posted"]) - date.fromisoformat(other["posted"])).days)
    except (ValueError, KeyError, TypeError):
        days = None
    if days is not None and days > 45:
        return 1

    # Compare explicit annual ranges only. An hourly rate or unknown salary
    # cannot disprove the identity of an otherwise compatible posting.
    def amounts(item):
        return [
            int(n) for n in re.findall(r"\$(\d{5,7})\b", item.get("salary", "").replace(",", ""))
        ]

    pay, other_pay = amounts(ad), amounts(other)
    if pay and other_pay and (max(pay) < min(other_pay) or max(other_pay) < min(pay)):
        return 1
    if specific:
        # Reordered sentences can break exact nine-word runs. Require broad
        # coverage of distinct word pairs in both a specific city and state.
        def pairs(text):
            words = re.findall(r"\w+", text.casefold())
            return set(zip(words, words[1:]))

        excerpt = pairs(ad["description"])
        if len(excerpt) >= 18 and len(excerpt & pairs(other["description"])) >= 0.8 * len(excerpt):
            return 3
    if overlap(ad["description"], other["description"]):
        return 3
    if specific and days is not None and days <= 7:
        return 2
    return 1


# Require a sufficiently clear winner. Ambiguous candidates should stay available for the user
# to review.
def choose(ad, candidates, peers):
    matches = defaultdict(dict)
    for candidate in candidates:
        text = candidate.get("description", "").strip()
        if (
            len(text) < max(180, len(ad["description"]) + 80)
            or text.endswith(("...", "…", "…]", "...]"))
            or len(text) >= 48000
        ):
            continue
        rank = confidence(ad, candidate)
        if rank:
            matches[rank].setdefault(" ".join(text.casefold().split()), candidate)
    if not matches:
        return None, ""
    rank = max(matches)
    donor = next(iter(matches[rank].values()))
    # The reverse match must also be unique. One board result can otherwise
    # silently overwrite several different openings advertised under one title.
    copies = (
        copy_key(ad)
        if rank == 4 and reference(ad) in (reference(donor), key(donor.get("requisition", "")))
        else None
    )
    competitors = any(
        other is not ad
        and (not copies or copy_key(other) != copies)
        and confidence(other, donor) >= rank
        for other in peers
    )
    if len(matches[rank]) > 1 or (rank == 2 and 1 in matches) or competitors:
        return (
            None,
            "Multiple possible listings. Check the employer’s posting before relying on this match.",
        )
    if rank <= 2:
        return None, "The location, dates or requisition could not confirm the same opening."
    return donor, ""


def eligible(j):
    return (
        j["source"] == "Adzuna"
        and not j.get("fullDescription")
        and not j.get("manualEntry")
        and "description" not in corrected(j)
        and not j.get("applied")
        and not j.get("submitted")
        and j.get("status") in {"Discovered", "Shortlisted", "Preparing", "Ready for review"}
    )


# Reparse a confident match through the job management helpers while retaining the original
# excerpt for comparison.
def enrich(db, incoming=(), *, automatic=False):
    # Include richer duplicates rejected by normal ingest, even when several
    # boards report the same role in a single refresh.
    if automatic and not latest(db, "description_queue").get("local", True):
        return dict(total=0, updated=0, review=0, message="Automatic local comparison is off.")
    # Use the desktop retention policy even for a manual local comparison.
    # Expired board text cannot be evidence for a fresh opening.
    policy = {**Settings().model_dump(), **latest(db, "settings")}
    records = [
        r
        for r in rows(db, "job")
        if not expiration.availability(r.body, r.stamp, policy)["label"].startswith("Expired")
    ]
    targets = [row for row in records if eligible(row.body)]
    index = defaultdict(list)
    peers = defaultdict(list)
    for target in targets:
        peers[role(target.body)].append(target.body)
    if targets:
        for j in chain((row.body for row in records), incoming):
            if (
                j["source"].split(" · ")[0] in SOURCES
                and j.get("sector") != "Federal"
                and not j.get("manualEntry")
                and "description" not in corrected(j)
            ):
                identity = role(j)
                if identity in peers:
                    index[identity].append(j)
    updated = review = flagged = 0
    for row in targets:
        ad = row.body
        company, title = role(ad)
        candidates = index.get((company, title), ()) if company and title else ()
        donor, reason = choose(ad, candidates, peers[company, title])
        if donor:
            try:
                fields = reparse(ad, donor["description"])
            except ValueError:
                reason = "The longer posting could not be parsed. Check the employer’s listing."
            else:
                row.body = dict(
                    ad,
                    **fields,
                    fullDescription=True,
                    manualFields=sorted(corrected(ad)),
                    enrichment=dict(source=donor["source"], excerpt=ad["description"]),
                    employerCheck={},
                    localOptions=[],
                )
                updated += 1
                continue
        # Keep ambiguous local alternatives in the same approval flow as
        # employer postings. Only explicit user confirmation can apply these.
        options = [
            dict(
                title=j["title"],
                locations=[j.get("location", "")],
                description=j["description"],
                url=j["url"],
                requisition=j.get("requisition", ""),
            )
            for j in candidates
            if reason
            and j.get("url", "").startswith("https://")
            and max(180, len(ad["description"]) + 80) <= len(j.get("description", "")) < 48000
            and not j["description"].rstrip().endswith(("...", "…"))
            and confidence(ad, j)
        ][:3]
        if reason and (
            reason != ad.get("enrichment", {}).get("reason")
            or options != ad.get("localOptions", [])
        ):
            row.body = dict(ad, enrichment={"reason": reason}, localOptions=options)
            flagged += 1
        if row.body.get("enrichment", {}).get("reason"):
            review += 1
    total = len(targets)
    # Count compared excerpts, including those without a usable local donor.
    stats.record(db, [stats.LOCAL], stats.LOCAL, total, updated)
    review_label = "needs review" if review == 1 else "need review"
    message = (
        f"Adzuna · {total} excerpts checked · {updated} enriched · "
        f"{review} {review_label} · {total - updated - review} partial"
    )
    if not automatic or updated or flagged:
        audit(db, message)
    return dict(total=total, updated=updated, review=review, message=message)
