# Uses skills.json to recognize names and aliases on both sides of a match. Separate coverage
# rules describe what a verified product demonstrates.
"""Shared IT vocabulary with spelling and product aliases; extraction is review-only."""

import json
import re
from pathlib import Path

CATALOG = json.loads(Path(__file__).with_name("skills.json").read_text())
ALIASES = {
    term.casefold(): name for name, variants in CATALOG.items() for term in [name, *variants]
}
PATTERN = re.compile(
    r"(?<!\w)(?:" + "|".join(map(re.escape, sorted(ALIASES, key=len, reverse=True))) + r")(?!\w)",
    re.I,
)


def canonical(s):
    return ALIASES.get(s.casefold(), s)


# Search free text for catalog terms. The longer alternatives run first to avoid consuming just
# part of a product name.
def detect(text):
    return list(dict.fromkeys(canonical(m.group()) for m in PATTERN.finditer(text)))


# Normalize an explicit list without splitting ordinary phrases into isolated words.
def listed(text):
    return list(
        dict.fromkeys(canonical(x.strip()) for x in re.split(r"[,;\n•|]", text) if x.strip())
    )


# Directional coverage preserves specific products in the original resume.
COVERAGE = json.loads(Path(__file__).with_name("skill_coverage.json").read_text())


# Expand verified skills in one direction. OpenVPN can support VPN, but knowing VPN does not
# establish OpenVPN experience.
def matching_skills(text):
    keys = {k.casefold() for k in listed(text)}
    return keys | {COVERAGE[k].casefold() for k in keys if k in COVERAGE}
