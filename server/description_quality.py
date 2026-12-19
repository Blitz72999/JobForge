# Assess stored posting text before the catalog or preparation worker trusts a score.

import json
import re
from pathlib import Path

# The standalone browser edition uses the same patterns. Do not treat a
# failed keyword parser or a missing required field alone as a cut-off.
RULES = {
    name: re.compile(pattern, re.I)
    for name, pattern in json.loads(
        Path(__file__).with_name("description_rules.json").read_text(encoding="utf-8")
    ).items()
}


def issue(j):
    source = j.get("source") or "Manual"
    text = (j.get("description") or "").strip()
    if source == "Adzuna" and not j.get("fullDescription"):
        return "Adzuna supplied an excerpt."
    if not text:
        # A user can intentionally enter structured criteria without prose.
        if source == "Manual" and any(j.get(k) for k in ("skills", "required", "specialized")):
            return ""
        return "The posting has no description."
    if RULES["training"].search(text):
        return "This appears to advertise training rather than employment."
    if RULES["ending"].search(text[-200:]) or RULES["teaser"].search(text[:1200]):
        return "The description appears to stop early or direct you to another page."
    if source.startswith("JSearch") and j.get("sector") == "Federal" and not j.get("specialized"):
        return "Check the full announcement in Federal Jobs."
    if len(text) > 1600:
        return ""
    criteria = RULES["requirements"].search(text)
    duties = RULES["duties"].search(text)
    # A syndicator's one-paragraph synopsis can mention both the duties
    # and a skill in a sentence, while omitting the actual lists.
    if source.startswith("JSearch") and (
        len(text) < 220 or (len(text) < 700 and "\n" not in text and RULES["summary"].search(text))
    ):
        return "Only a brief search excerpt is available."
    if criteria and duties:
        return ""
    if len(text) <= 500 and (not criteria or RULES["summary"].search(text)):
        return "Only a short description or summary is available."
    if len(text) < 1000 and RULES["summary"].search(text) and not (criteria and duties):
        return "This looks like a condensed posting."
    if not criteria and (
        RULES["syndicated"].search(source + " " + j.get("url", "")) or (len(text) < 1000 and duties)
    ):
        return "The posting may omit the qualifications section."
    return ""


def qualify(j, result, weights):
    # Never mutate the cached result. Two jobs can have identical derived
    # fields and very different source text. Preserve the old numeric value
    # only for diagnostics, outside ranking and automatic draft decisions.
    reason = issue(j)
    substantive = any(k not in ("Location", "Salary") and weights[k] for k in result["scores"])
    if not reason and (substantive or result["score"] is None):
        return result
    return dict(
        result,
        score=None,
        rawScore=result["score"],
        provisionalScore=result["score"] if substantive else None,
        descriptionIssue=reason,
        confidence="Limited",
        recommendation="Skip" if result["criticalGaps"] else "Review",
        explanation=reason or "Pay and location alone cannot establish a qualification match.",
    )
