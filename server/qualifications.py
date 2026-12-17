# Reassembles prose into evidence units shared by jobs.match and the federal qualification
# matrix.
"""Parse posting prose independently of the comma-separated technical skills list."""

import json
import re
from pathlib import Path

# Keep numbered competencies intact. Only split inline numbers at list boundaries,
# so "one (1) year", decimal values and years remain part of the requirement.
MARKER = r"(?:\d{1,3}[.)]|\(\d{1,3}\))"
NUMBERED = re.compile(rf"^{MARKER}(?:\s+|$)")
BREAK = re.compile(rf"(?<=[.:;])\s+(?={MARKER}\s)")
CONTINUATION = re.compile(
    r"^(?:[,;:.)]|(?:and|or|if|with|of|to|including|which|that|in addition|such as)\b)", re.I
)
SENTENCE = re.compile(
    r"(?<!\b[A-Za-z]\.)(?<!\be\.g\.)(?<!\bi\.e\.)(?<=\.)\s+(?=[A-Z]|\d{1,2}\+?\s+(?:years?|yrs?)\b)"
)
DURATION = re.compile(
    r"\b(?:\d{1,2}\+?|one|two|three|four|five|six|seven|eight|nine|ten)"
    r"(?:\s*\(\d{1,2}\))?[ -]+(?:years?|yrs?)\b|\b(?:52 weeks?|12 months?)\b",
    re.I,
)


def experience_line(text):
    return DURATION.search(text) and (
        re.search(
            r"\b(?:experience|specialized|equivalent|working|performing|managing|supporting)\b",
            text,
            re.I,
        )
        or re.search(r"\b\d+\+?\s+years?\b", text, re.I)
    )


# Attach orphaned numbers and wrapped continuations to their text. Preserve independent bullets
# even when their contents include commas or grades.
def paragraphs(text):
    """Repair wrapped prose while retaining explicit lists and distinct lines."""
    blocks = []
    pending = ""
    for part in BREAK.sub("\n", text).replace("•", "\n• ").splitlines():
        line = " ".join(part.split())
        if not line:
            continue
        bullet = re.match(r"^[-*•▪]\s+", line)
        if bullet:
            line = line[bullet.end() :]
        if re.fullmatch(MARKER, line):
            pending = line
            continue
        if pending:
            line, pending = pending + " " + line, ""
        if blocks and not bullet and not NUMBERED.match(line):
            prev = blocks[-1]
            if (
                prev.endswith((",", ":", "-", "–", "—", "("))
                or (not prev.endswith((".", "!", "?")) and CONTINUATION.match(line))
                or (not prev.endswith((".", "!", "?", ";")) and line[:1].islower())
            ):
                blocks[-1] += ("" if line.startswith((",", ";", ".", ")")) else " ") + line
                continue
        blocks.append(line)
    for block in blocks:
        if NUMBERED.match(block):
            yield block
        else:
            yield from SENTENCE.split(block)


# Strip numbering and punctuation only for comparison. Keep the original line for the user to
# read.
def identity(text):
    return NUMBERED.sub("", text).strip().rstrip(".;").casefold()


def requirements(*sources):
    """Prefer complete numbered source text over duplicated extraction snippets."""
    result = {}
    for source in sources:
        for line in paragraphs(source or ""):
            key = identity(line)
            if not key or not any(c.isalnum() for c in key):
                continue
            if key not in result or NUMBERED.match(line):
                result[key] = line
    return list(result.values())


# Merge specialized experience with extracted requirements. Prefer the complete numbered form
# when both describe the same requirement.
def required_rows(job):
    full = requirements(job.get("specialized"))
    extra = requirements(job.get("required"))
    if not full:
        return extra
    # Older imports may have extracted only a fragment of a longer summary.
    rows = {identity(s): s for s in full}
    summary = "\n".join(rows)
    for line in extra:
        key = identity(line)
        if key in rows and NUMBERED.match(line) and not NUMBERED.match(rows[key]):
            rows[key] = line
        elif key not in rows and not (len(key) >= 18 and key in summary):
            rows[key] = line
    return list(rows.values())


# These explanations stay in the source posting, separate from evidence scoring.
RULES = json.loads(Path(__file__).with_name("match_rules.json").read_text(encoding="utf8"))
HEADING = re.compile(RULES["heading"], re.I)
BENEFITS = re.compile(RULES["benefits"], re.I)
LEGAL = re.compile(RULES["legal"], re.I)
ADMIN = re.compile("^(?:" + "|".join(RULES["administrative"]) + ")", re.I)


# Skip headings and administrative boilerplate but keep substantive requirements that happen to
# mention the same words.
def scored_requirement(text):
    key = identity(text)
    if HEADING.match(key):
        return False
    if re.search(
        r"\b(?:must have|must possess|years? of experience|specialized experience|security clearance|citizenship)\b",
        key,
    ):
        return True
    return not (ADMIN.match(key) or (BENEFITS.search(key) and not LEGAL.search(key)))


# Group repeated citizenship, clearance and eligibility text. Benefits eligibility alone should
# not trigger a hiring warning.
def verification_flags(job):
    flags = []
    seen = set()
    for field in ("citizenship", "clearance", "eligibility"):
        lines = []
        for line in job.get(field, "").splitlines():
            key = identity(line)
            if not key or key in seen:
                continue
            if field == "eligibility" and BENEFITS.search(line) and not LEGAL.search(line):
                continue
            seen.add(key)
            lines.append(line)
        if lines:
            flags.append("Confirm " + field + " · " + "\n".join(lines))
    return flags
