# Recover reading order and section boundaries for parse_resume before it builds the editable profile.

import json
import re
import unicodedata
from pathlib import Path

from docx.table import Table
from docx.text.paragraph import Paragraph

from .skills import detect


def compact(label):
    # Ignore decorative separators and letter spacing only in headings. Never
    # remove punctuation from body text such as C++, dates, or employer names.
    label = unicodedata.normalize("NFKC", label).lower().replace("&", "and").replace("/", "and")
    return re.sub(r"[^a-z0-9]", "", label).removesuffix("continued")


LABELS = json.loads(Path(__file__).with_name("resume_sections.json").read_text())
HEADINGS = {compact(label): field for field, labels in LABELS.items() for label in labels}
# Some exporters drop paragraph breaks. Recover labels with a colon after
# punctuation or in capitals, without splitting prose like "my skills include".
LABEL_PATTERN = "|".join(re.escape(label) for labels in LABELS.values() for label in labels)
INLINE = re.compile(rf"(?i)(?<!\S)({LABEL_PATTERN})\s*[:：]")
RUN_IN = re.compile(
    r"^("
    + "|".join(
        re.escape(label.upper())
        for labels in LABELS.values()
        for label in labels
        if " " in label
        or label in ("summary", "experience", "education", "skills", "certifications")
    )
    + r") +(?=[A-Z\d])"
)


def separate_labels(text):
    for line in text.splitlines():
        start = 0
        if ":" in line or "：" in line:
            for match in INLINE.finditer(line):
                if match.start() == start:
                    continue
                prefix = line[start : match.start()].rstrip()
                if prefix and (match[1].isupper() or prefix.endswith((".", "|", ";", "•"))):
                    yield prefix.rstrip("|;• ").strip()
                    start = match.start()
        if rest := line[start:].strip():
            yield rest


SEPARATOR = re.compile(r"[:：\t|]|\s+[-–—•]\s+|[ ]{2,}")
PREFIX = re.compile(r"^(?:[•#*▪►▶\s_–—-]+|\d{1,2}[.)]\s*)+")


def heading(line):
    """Accept a whole label or a delimited label with its first value on the same line."""
    line = PREFIX.sub("", line)
    if len(line) <= 90 and (key := HEADINGS.get(compact(line))):
        return key, ""
    # Work from the longest prefix first, including space between label words.
    for sep in reversed(list(SEPARATOR.finditer(line, 0, 91))):
        if key := HEADINGS.get(compact(line[: sep.start()])):
            return key, line[sep.end() :].strip()
    if match := RUN_IN.match(line):
        return HEADINGS[compact(match[1])], line[match.end() :]
    return None, line


def docx_lines(container):
    # Keep tables between their surrounding paragraphs. Merged cells repeat
    # in python-docx's grid, so read their contents only on the first visit.
    for block in container.iter_inner_content():
        if isinstance(block, Paragraph):
            yield block.text
        elif isinstance(block, Table):
            seen = set()
            rows = []
            for row in block.rows:
                values = []
                for cell in row.cells:
                    value = ""
                    if cell._tc not in seen:
                        seen.add(cell._tc)
                        value = "\n".join(docx_lines(cell)).strip()
                    values.append(value)
                rows.append(values)
            # Two headings in one row indicate side-by-side sections. For
            # ordinary title/employer/date rows retain the cell boundaries.
            if any(sum(bool(heading(x.split("\n", 1)[0])[0]) for x in row) >= 2 for row in rows):
                for index in range(max(map(len, rows))):
                    for row in rows:
                        if index < len(row):
                            yield row[index]
            else:
                for row in rows:
                    cells = [x for x in row if x]
                    if any("\n" in x or heading(x)[0] for x in cells):
                        yield from cells
                    else:
                        yield "\t".join(cells)


def pdf_text(page):
    # PDF content streams often alternate left and right columns at each
    # baseline. Retain the reader's usual line wrapping on ordinary pages.
    runs = []

    def collect(text, cm, tm, font, size):
        if text.strip():
            x = tm[4] * cm[0] + tm[5] * cm[2] + cm[4]
            y = tm[4] * cm[1] + tm[5] * cm[3] + cm[5]
            runs.append((x, y, text.strip()))

    plain = page.extract_text(visitor_text=collect) or ""
    width = float(page.mediabox.width)
    if page.rotation or not runs or any("\n" in s for _, _, s in runs):
        return plain
    # Require two aligned section starts and content on both sides before
    # changing the order. A right-aligned date alone is never a column.
    labels = [(x, y) for x, y, s in runs if heading(s)[0]]
    if len(labels) < 2:
        return plain
    left = min(x for x, _ in labels)
    right = min((x for x, _ in labels if x - left > width * 0.24), default=None)
    if right is None:
        return plain
    top = max(y for _, y in labels)
    split = right - width * 0.04
    columns = [[], [], []]
    for x, y, s in runs:
        columns[0 if y > top + 3 else 1 if x < split else 2].append((x, y, s))
    if min(len(columns[1]), len(columns[2])) < 2:
        return plain
    lines = []
    for column in columns:
        previous = None
        for _, y, s in sorted(column, key=lambda run: (-run[1], run[0])):
            if previous is not None and abs(previous - y) < 2:
                lines[-1] += " " + s
            else:
                lines.append(s)
            previous = y
    return "\n".join(lines)


def join_labels(lines):
    # Some templates put the two halves of a heading on separate lines.
    i = 0
    while i < len(lines):
        line = lines[i]
        i += 1
        if i < len(lines) and len(line) < 40 and not heading(line)[0]:
            combined = line + " " + lines[i]
            if heading(combined)[0]:
                line = combined
                i += 1
        yield line


ACADEMIC = re.compile(r"(?i)\b(?:university|college|high school|polytechnic)\b")
QUALIFICATION = re.compile(
    r"(?i)^(?:bachelor|master|associate)(?:'s|’s)? (?:of|in|degree)|^(?:[bm]\.?(?:sc|s|a|ba)|ph\.?d)\b"
)
JOB_DATES = re.compile(
    r"(?i)\b(?:19|20)\d{2}\s*(?:[–—-]|to)\s*(?:present|current|now|(?:[a-z]{3,9}\.? |\d{1,2}/)?(?:19|20)\d{2})\b"
)


def infer(line, following, section):
    # Look for short, high-confidence boundaries if a template omits labels.
    # Keep sentences about a degree or an old project inside the author's prose.
    if len(line) > 180 or line.startswith(("-", "•", "*")):
        return None
    if QUALIFICATION.search(line) or (
        ACADEMIC.search(line)
        and (
            QUALIFICATION.search(following)
            or (re.search(r"\b(?:19|20)\d{2}$", line) and not JOB_DATES.search(line))
        )
    ):
        return "education"
    if (
        section in ("intro", "summary", "contact")
        and len(re.split(r"[,;|•]", line)) >= 3
        and len(detect(line)) >= 2
        and not line.endswith(".")
        and not JOB_DATES.search(line)
    ):
        return "skills"
    if section in ("intro", "summary", "skills", "contact"):
        if JOB_DATES.search(line) or (
            JOB_DATES.match(following) and not line.endswith((".", "!", "?")) and len(line) < 90
        ):
            return "experience"
    return None
