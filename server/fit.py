# Build one evidence inventory per verified profile. Match calculations
# consume it without promoting inferred skills to the user's saved resume.
import json
import re
from datetime import date
from functools import lru_cache
from pathlib import Path

from .skills import detect, matching_skills

WORDS = re.compile(
    r"\b(no|never|without|lack(?:s|ing)?|not|interested in|learning|studying|planning to|seeking|aspiring|want to)\b",
    re.I,
)
DURATION = re.compile(
    r"\b(\d{1,2}(?:\.\d+)?|one|two|three|four|five)\s*(?:\+|or more|[-–] *\d+)?\s*(years?|months?|weeks?)\b",
    re.I,
)


def month(value, today):
    if value.lower() in ("current", "now", "present", "ongoing"):
        return today
    if not re.fullmatch(r"(?:19|20)\d\d-(?:0[1-9]|1[012])", value):
        return None
    return int(value[:4]) * 12 + int(value[-2:])


# The browser and desktop use the same action patterns. Each component
# needs its own evidence. Configuring a system never proves installation.
RULES = json.loads(Path(__file__).with_name("competencies.json").read_text())
SPECIALTIES = set(RULES["specialties"])
SYSTEM = re.compile(RULES["systems"], re.I)
COMPONENTS = {
    name: (re.compile(rule["need"], re.I), re.compile(rule["proof"], re.I), rule.get("system"))
    for name, rule in RULES["rules"].items()
}


@lru_cache(4096)
def competencies(line, proof=False):
    if proof and WORDS.search(line):
        return ()
    return tuple(
        name
        for name, (need, evidence, system) in COMPONENTS.items()
        if (evidence if proof else need).search(line) and (not system or SYSTEM.search(line))
    )


def specialties(title, required):
    # A named development specialty is central to the role. Don't make
    # alternative languages or merely preferred experience hard requirements.
    names = []
    if re.search(
        r"\b(?:developers?|engineers?|programmers?|architects?|administrators?|specialists?|analysts?|consultants?|admins?)\b",
        title,
        re.I,
    ) and not re.search(r"\bor\b|preferred|optional", title, re.I):
        names.extend(x for x in detect(title) if x in SPECIALTIES)
    for line in required.splitlines():
        if re.search(
            r"\b(?:or|preferred|optional|desirable|plus|learning|not|without)\b", line, re.I
        ):
            continue
        if re.search(r"\b(?:must|required|mandatory|minimum)\b", line, re.I):
            names.extend(x for x in detect(line) if x in SPECIALTIES)
    return list(dict.fromkeys(names))


def coverage(line):
    if WORDS.search(line):
        return set()
    names = detect(line) + list(competencies(line, True))
    # Only credit practical support activities when both action and
    # context are present. Product names alone are insufficient.
    if re.search(
        r"\b(resolved|triaged|handled|managed|responded to|closed)\b.{0,45}\b(support|service desk|help ?desk|IT) tickets?\b",
        line,
        re.I,
    ):
        names.append("Help Desk")
    if re.search(
        r"\b(assisted|supported|helped|guided|trained)\b.{0,30}\b(customers?|end.users?|clients?)\b",
        line,
        re.I,
    ):
        names.append("Customer Service")
    return matching_skills(",".join(names))


@lru_cache(4)
def inventory(skills, experience, projects, federal, achievements, roles, today):
    known = matching_skills(skills)
    quotes = {}
    periods = {}

    def collect(section, text, start=None, end=None):
        for line in text.splitlines():
            if not line.strip():
                continue
            for name in coverage(line):
                if name not in known:
                    quotes.setdefault(name, dict(section=section, text=line.strip()[:400]))
                if start and end and start <= min(end, today):
                    periods.setdefault(name, set()).update(range(start, min(end, today) + 1))

    # A comma-separated skills list must not turn unrelated neighboring
    # entries (e.g. software and customer support) into one inferred action.
    for skill in re.split(r"[,;|•]", skills):
        collect("Verified skills", skill)
    for section, text in (
        ("Experience", experience),
        ("Projects", projects),
        ("Achievement library", achievements),
        ("Federal experience", federal),
    ):
        collect(section, text)
    for role in json.loads(roles):
        collect(
            role.get("employer") or "Employment record",
            role.get("title", "") + "\n" + role.get("description", ""),
            month(role.get("start", ""), today),
            month(role.get("end", ""), today),
        )
    return known | quotes.keys(), quotes, periods


def duration(line, periods):
    # A role is an upper estimate of exposure, never a claim of continuous
    # use. Skip ambiguous multiple targets, alternatives and federal equivalency.
    numbers = DURATION.findall(line)
    skills = detect(line)
    if (
        len(numbers) != 1
        or len(skills) != 1
        or re.search(r"\b(?:GS|equivalent|preferred|or)\b", line, re.I)
    ):
        return None
    value, unit = numbers[0]
    value = float(dict(one=1, two=2, three=3, four=4, five=5).get(value.lower(), value))
    needed = round(value * dict(y=12, m=1, w=12 / 52)[unit.lower()[0]])
    found = len(periods.get(skills[0].casefold(), ()))
    if not found or not needed:
        return None
    return dict(skill=skills[0], months=found, required=needed)


def clock():
    today = date.today()
    return today.year * 12 + today.month
