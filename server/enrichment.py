# Looks for a fuller description among postings already available locally. This path spends no
# additional search credits.
"""Compare Adzuna excerpts with local feed results, without contacting providers."""

import re
from collections import defaultdict
from datetime import date
from itertools import chain

from .db import audit, rows
from .job_management import corrected, reparse
from .jobs import STATE_NAMES, key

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
    title = re.sub(r"\bsr\b", "senior", j["title"].casefold())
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
    return city, state


def reference(j):
    # Aggregator IDs are internal to each service. Only compare employer references
    # in the text for conflicts, never treat differing feed IDs as a conflict.
    for value in REFERENCE.findall(j.get("description", "")):
        if any(c.isdigit() for c in value):
            return key(value)
    return ""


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
    left, right = key(ad.get("requisition", "")), key(other.get("requisition", ""))
    if (a and a in (b, right)) or (b and b == left) or (left and left == right):
        return 4
    specific = bool(city and city == town and state and state == region)
    try:
        days = abs((date.fromisoformat(ad["posted"]) - date.fromisoformat(other["posted"])).days)
    except (ValueError, KeyError, TypeError):
        days = None
    if days is not None and days > 45:
        return 1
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
    competitors = any(other is not ad and confidence(other, donor) >= rank for other in peers)
    if len(matches[rank]) > 1 or (rank == 2 and 1 in matches) or competitors:
        return (
            None,
            "Multiple possible listings. Check the employer’s posting before relying on this match.",
        )
    if rank == 1:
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
    records = list(rows(db, "job"))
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
                )
                updated += 1
                continue
        if reason and reason != ad.get("enrichment", {}).get("reason"):
            row.body = dict(ad, enrichment={"reason": reason})
            flagged += 1
        if row.body.get("enrichment", {}).get("reason"):
            review += 1
    total = len(targets)
    review_label = "needs review" if review == 1 else "need review"
    message = (
        f"Adzuna · {total} excerpts checked · {updated} enriched · "
        f"{review} {review_label} · {total - updated - review} partial"
    )
    if not automatic or updated or flagged:
        audit(db, message)
    return dict(total=total, updated=updated, review=review, message=message)
