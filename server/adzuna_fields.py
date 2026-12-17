# Interprets the short descriptions and structured metadata available from Adzuna. Keep work
# schedule separate from contract type.
"""Evidence available in Adzuna's short US search results."""

import re

HOURS = re.compile(r"\b(full|part)[ -]?time\b", re.I)
TYPE = re.compile(
    r"\b(permanent(?! residen)|temporary|contract(?! (?:award|management|requirements))|internship)\b",
    re.I,
)


# Only treat an explicit country component as country evidence. The display label may contain
# just a city and county.
def location(place):
    area = [x.strip() for x in place.get("area") or [] if isinstance(x, str) and x.strip()]
    us = bool(
        area and area[0].casefold() in {"us", "usa", "united states", "united states of america"}
    )
    parts = area[1:] if us else area
    label = (place.get("display_name") or "").strip()
    if not label and parts:
        label = ", ".join(dict.fromkeys([parts[-1], parts[0]]))
    return label, "US" if us else ""


def contract(record):
    schedule = {"full_time": "Full-time", "part_time": "Part-time"}.get(
        record.get("contract_time"), ""
    )
    appointment = {"contract": "Contract", "permanent": "Permanent"}.get(
        record.get("contract_type"), ""
    )
    return dict(schedule=schedule, appointment=appointment, employment=schedule or appointment)


def enrich(job):
    # Earlier imports placed both contract fields into employment.
    text = "\n".join([job.employment, job.title, job.description])
    if not job.schedule and (hours := HOURS.search(text)):
        job.schedule = hours[1].capitalize() + "-time"
    if not job.appointment and (kind := TYPE.search(text)):
        job.appointment = kind[1].capitalize()
    if not job.employment:
        job.employment = job.schedule or job.appointment
    if not job.mode:
        workplace = re.search(
            r"\b(?:hybrid|on[- ]?site|remote(?! (?:access|support|desktop|management|control))|work from home)\b",
            job.title + "\n" + job.location + "\n" + job.description,
            re.I,
        )
        if workplace:
            job.mode = {"hybrid": "Hybrid", "remote": "Remote", "work from home": "Remote"}.get(
                workplace[0].lower(), "On-site"
            )


# Keep bullets under their nearest heading and stop at unrelated sections such as benefits.
def qualifications(job):
    """Keep the bullets below a pasted heading, stopping at the next section."""
    sections = {"required": [], "preferred": []}
    active = ""
    for raw in job.description.splitlines():
        line = raw.strip().strip("•*- ").strip()
        if not line:
            continue
        heading = re.fullmatch(
            r"(?:(?P<pref>preferred|desired|nice to have)|minimum|basic|required)?\s*"
            r"(?:qualifications|requirements|skills|experience|what you bring|what you need)?\s*:?",
            line,
            re.I,
        )
        if heading and line != ":":
            active = "preferred" if heading["pref"] else "required"
        elif line.endswith(":") or re.fullmatch(
            r"(?:job |key )?(?:responsibilities|duties|benefits|compensation|about us|what we offer|what you.ll do|how to apply|salary|overview|equal opportunity.*)",
            line,
            re.I,
        ):
            active = ""
        elif active:
            sections[active].append(line)
    for field, entries in sections.items():
        if entries and not getattr(job, field):
            setattr(job, field, "\n".join(entries)[:4000])


# On a repeat import, fill missing fields for the same ad while leaving user corrections and
# application records intact.
def backfill(row, incoming):
    """Recover missing provider fields on a normal refresh of the same ad."""
    old = row.body
    if (
        not incoming.requisition
        or incoming.requisition != old.get("requisition")
        or old.get("applied")
        or old.get("original")
        or old.get("manualEntry")
    ):
        return
    fields = {"country", "location", "salary", "schedule", "employment", "appointment", "posted"}
    additions = {
        k: getattr(incoming, k)
        for k in fields & incoming._provided
        if not old.get(k) and k not in old.get("manualFields", [])
    }
    if additions:
        if "sourceFields" in old:
            additions["sourceFields"] = sorted(set(old["sourceFields"]).union(additions))
        row.body = {**old, **additions, "analysis": None}
