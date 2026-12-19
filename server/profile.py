# Turns an uploaded file into editable fields. The original is stored by main.upload and only a
# later verification creates a profile version.
import io
import re
import zipfile
from pathlib import Path

from docx import Document
from fastapi import HTTPException
from pydantic import BaseModel, ConfigDict, Field
from pypdf import PdfReader

from .resume_sections import (
    ACADEMIC,
    docx_lines,
    heading,
    infer,
    join_labels,
    pdf_text,
    separate_labels,
)
from .skills import detect, listed


class Input(BaseModel):
    model_config = ConfigDict(str_max_length=50000, str_strip_whitespace=True, extra="forbid")


class History(Input):
    title: str = ""
    employer: str = ""
    location: str = ""
    start: str = ""
    end: str = ""
    description: str = ""


class School(Input):
    location: str = ""
    concentration: str = ""
    school: str = ""
    degree: str = ""
    major: str = ""
    start: str = ""
    end: str = ""


# Reproduce the earlier parser so an upgrade can distinguish untouched defaults from
# user-edited work history.
def legacy_records(experience, education):
    # Only propose unambiguous pipe-delimited rows. The profile editor requires verification.
    roles = []
    schools = []
    active = None
    for line in experience.splitlines():
        if line.strip().startswith(("•", "-", "*")):
            if active:
                active.description = (active.description + "\n" + line).strip()
        elif "|" in line:
            parts = [x.strip() for x in line.split("|")]
            active = History(title=parts[0], employer=parts[1])
            roles.append(active)
            for cell in parts[2:]:
                dates = re.split(r"\s+(?:-|–|—|to)\s+", cell, flags=re.I)
                if len(dates) == 2 and re.search(r"\d{4}", cell):
                    active.start, active.end = dates
                elif cell and not active.location:
                    active.location = cell
        elif line.strip():
            active = None
    for line in education.splitlines():
        if "|" in line:
            school, degree, major, *_ = [x.strip() for x in line.split("|")] + [""]
            schools.append(School(school=school, degree=degree, major=major))
    return dict(roles=roles[:50], schools=schools[:30])


MONTHS = "jan feb mar apr may jun jul aug sep oct nov dec".split()
YEAR = r"(?:19|20)\d{2}"
MONTH = r"(?:0?[1-9]|1[0-2])"
DATE = rf"(?:(?:jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*\.?[ ,]+{YEAR}|{YEAR}[-/]{MONTH}|{MONTH}[-/]{YEAR}|{YEAR})"
PERIOD = re.compile(
    rf"(?i)(?<!\d)({DATE})\s*(?:[-–—]|\bto\b)\s*({DATE}|present|current|now|ongoing)\s*$"
)
GRAD = re.compile(rf"(?i)(?<!\d)({DATE})\s*$")
DEGREE = re.compile(
    r"(?i)^(?:master|bachelor|associate|doctor|diploma|certificate|(?:[bma]\.?\s?(?:s|a|sc|ba|eng)|ph\.?d)\b)"
)
DETAIL = re.compile(
    r"(?i)^(?:concentration|gpa|major|minor|honors|coursework|scholarship|relevant coursework)\s*:"
)


def normalized_date(value):
    if re.fullmatch(YEAR, value):
        return value
    if not re.search(r"\d", value):
        return "Present"
    a, b = re.split(r"[ ,./-]+", value)
    if len(a) == 4 and a.isdigit():
        return f"{a}-{int(b):02d}"
    month = int(a) if a.isdigit() else MONTHS.index(a[:3].lower()) + 1
    return f"{b}-{month:02d}"


def strip_dates(line, record):
    match = PERIOD.search(line)
    if match:
        record.start, record.end = map(normalized_date, match.groups())
    elif isinstance(record, School) and (match := GRAD.search(line)):
        record.end = normalized_date(match[1])
    else:
        return line
    return line[: match.start()].rstrip(" |•·,–—-\t")


# Identify work and education blocks, then attach dates and following details to their
# corresponding records for autofill.
def structured(experience, education):
    roles = []
    schools = []
    active = None
    for line in map(str.strip, experience.splitlines()):
        if not line:
            continue
        if line.startswith(("•", "-", "*")):
            if active:
                active.description = (active.description + "\n" + line).strip()
            continue
        record = History()
        heading = strip_dates(line, record)
        parts = [x.strip() for x in re.split(r"[|\t]", heading) if x.strip()]
        # Accept common inline title / organization separators only on
        # dated rows. A dash inside an ordinary duty is not a new job.
        if len(parts) == 1 and record.start:
            parts = re.split(r"\s+(?:at|@|–|—|-)\s+", heading, maxsplit=1, flags=re.I)
        if len(parts) >= 2:
            record.title, record.employer = parts[:2]
            for cell in parts[2:]:
                value = strip_dates(cell, record) if not record.start else cell
                if value and not record.location:
                    record.location = value
            roles.append(record)
            active = record
        elif active and record.start and not active.start and not active.description:
            active.start, active.end = record.start, record.end
            if heading:
                active.location = heading
        elif (
            active
            and not record.start
            and not active.description
            and not active.location
            and re.fullmatch(r".+, [A-Z]{2}(?: \(.*\))?|Remote", line)
        ):
            active.location = line
        elif active and not record.start:
            active.description = (active.description + "\n" + line).strip()
        else:
            active = None

    current = None
    pending_school = None
    for line in map(str.strip, education.splitlines()):
        if not line:
            continue
        if DETAIL.match(line):
            for cell in line.split("|"):
                label, _, value = cell.partition(":")
                if current and label.strip().lower() in ("major", "concentration"):
                    setattr(current, label.strip().lower(), value.strip())
            continue
        record = School()
        heading = strip_dates(line, record)
        parts = [x.strip() for x in re.split(r"[|\t]", heading) if x.strip()]
        # School-first layouts often put the degree on its own line.
        if len(parts) == 1 and ACADEMIC.search(heading) and not DEGREE.match(heading):
            if current and not current.school:
                current.school = heading
                if record.end:
                    current.end = record.end
            else:
                record.school = heading
                pending_school = record
            continue
        if current and record.end and len(parts) < 2 and not DEGREE.match(heading):
            current.start, current.end = record.start, record.end
            current.location = heading
            continue
        if not parts:
            continue
        if DEGREE.match(parts[0]):
            degree = parts[0]
            if len(parts) > 1:
                record.school = parts[1]
            elif pending_school:
                record.school = pending_school.school
                if not record.end:
                    record.start, record.end = pending_school.start, pending_school.end
        elif len(parts) >= 2:
            record.school, degree = parts[:2]
        elif current and not current.school:
            current.school = heading
            continue
        else:
            continue
        fields = re.split(r"\s+(?:in|–|—|-)\s+|,\s+", degree, maxsplit=1, flags=re.I)
        record.degree = fields[0]
        if len(fields) > 1:
            record.major = fields[1]
        elif len(parts) > 2 and not DETAIL.match(parts[2]):
            record.major = parts[2]
        pending_school = None
        schools.append(record)
        current = record
    return dict(roles=roles[:50], schools=schools[:30])


# Offer a newer interpretation only for missing or unchanged legacy fields. Leave the saved
# version intact.
def suggested_updates(p):
    """Only prefill missing or unchanged v1 imports. Never modify the verified record."""
    if not p or p.get("autofillVersion", 0) >= 2:
        return {}
    args = p.get("experience", ""), p.get("education", "")
    old = legacy_records(*args)
    updates = {}
    for key, rows in structured(*args).items():
        saved = p.get(key, [])
        if not rows or (
            saved
            and saved
            != [
                x.model_dump(exclude={"location", "concentration"} if key == "schools" else set())
                for x in old[key]
            ]
        ):
            continue
        proposed = [x.model_dump() for x in rows]
        if saved != proposed:
            updates[key] = proposed
    return updates


class ResumeSections(Input):
    experience: str = ""
    education: str = ""


# The server accepts only these fields at verification. The original ID points to the stored
# upload, separate from the reviewed values.
class Profile(Input):
    autofillVersion: int = 2
    roles: list[History] = Field(default_factory=list, max_length=50)
    schools: list[School] = Field(default_factory=list, max_length=30)
    name: str = Field(min_length=1, max_length=140)
    email: str = ""
    phone: str = ""
    location: str = ""
    links: str = ""
    summary: str = ""
    experience: str = ""
    skills: str = ""
    education: str = ""
    projects: str = ""
    # Additional verified outcomes are available to the writer, but are
    # never copied wholesale into the master employment section.
    achievements: str = ""
    certifications: str = ""
    clearance: str = ""
    authorization: str = ""
    eligibility: str = ""
    availability: str = ""
    salary: str = ""
    federal: str = ""
    original: int | None = None
    verified: bool


# Bound the input before extracting text from PDF, DOCX or TXT. Section headings guide field
# assignment and skills.detect supplements explicit terms.
def parse_resume(name, raw):
    ext = Path(name).suffix.lower()
    stream = io.BytesIO(raw)
    if not raw or len(raw) > 5_000_000:
        raise HTTPException(413, "Choose a nonempty file under 5 MB")
    try:
        if ext == ".docx":
            with zipfile.ZipFile(stream) as z:
                if sum(i.file_size for i in z.infolist()) > 25000000:
                    raise ValueError()
            text = "\n".join(docx_lines(Document(stream)))
        elif ext == ".pdf":
            reader = PdfReader(stream)
            if len(reader.pages) > 30:
                raise ValueError()
            text = "\n".join(pdf_text(p) for p in reader.pages)
        elif ext == ".txt":
            text = raw.decode("utf-8-sig")
        else:
            raise ValueError()
        if not text.strip() or len(text) > 50000 or "\x00" in text:
            raise ValueError()
    except Exception:
        raise HTTPException(
            422, "Use a text-based PDF, DOCX or UTF-8 TXT with up to 50,000 characters"
        )
    lines = [x for x in separate_labels(text) if x]
    if ext == ".pdf":
        lines = [re.sub(r"^\x7f ", "• ", x) for x in lines]
        lines = [x for x in lines if not re.search(r"\|\s*\|\s*\d+$", x)] or lines
    lines = list(join_labels(lines))
    # A heading or contact line at the top is not a name. Leave the name
    # blank for review rather than discarding the first section.
    result = {"name": ""}
    if "@" in lines[0] and "|" in lines[0] and "@" not in lines[0].split("|")[0]:
        lines[:1] = [part.strip() for part in lines[0].split("|", 1)]
    if not heading(lines[0])[0] and "@" not in lines[0]:
        result["name"] = lines.pop(0)[:140]
    section = "intro"
    categorized = False
    chunks = {}
    for index, line in enumerate(lines):
        key, value = heading(line)
        if key:
            section = key
            categorized = False
            if key != "unassigned":
                line = value
            if not line:
                continue
        elif section in ("intro", "summary", "contact"):
            # Extract contact details before inferring work from nearby dates.
            if (
                "@" in line
                and "|" in line
                and re.fullmatch(r"[^|]+, [A-Z]{2}(?: \d{5})?", line.split("|")[0].strip())
            ):
                result["location"], line = map(str.strip, line.split("|", 1))
        if section in ("intro", "summary", "contact"):
            for label, pattern in [
                ("email", r"[\w.+-]+@[\w.-]+\.[a-zA-Z]+"),
                ("phone", r"(?:\+?1[-. ]?)?\(?\d{3}\)?[-. ]?\d{3}[-. ]?\d{4}"),
                ("links", r"(?:https?://|(?:www\.)?linkedin\.com/)\S+"),
            ]:
                if m := re.search(pattern, line):
                    result[label] = m[0]
                    line = line.replace(m[0], "").strip(" |,")
            if not line or re.fullmatch(
                r"(?i)(?:e-?mail|phone|mobile|tel|linkedin|website)\s*:", line
            ):
                continue
            if re.fullmatch(r"[^,|]{1,60}, [A-Z]{2}(?: \d{5})?", line):
                result["location"] = line
                continue
        if not key:
            following = lines[index + 1] if index + 1 < len(lines) else ""
            inferred = infer(line, following, section)
            if inferred:
                section = inferred
            elif section in ("intro", "summary", "contact") and (
                (section == "intro" and line.startswith(("• ", "- ", "* ")))
                or (
                    line.isupper()
                    and re.fullmatch(r"[A-Z ]{4,45}:?", line)
                    and " " in line
                    and not detect(line)
                )
                or (
                    section == "intro"
                    and sum(map(len, chunks.get("summary", []))) + len(line) > 600
                )
            ):
                # Unlabelled lists and unfamiliar headings need a human
                # decision. Keep this material out of the verified narrative.
                section = "unassigned"
        field = {"intro": "summary", "contact": "unassigned"}.get(section, section)
        parts = chunks.setdefault(field, [])
        last = parts[-1] if parts else ""
        wrap = (
            ext == ".pdf"
            and field in ("experience", "projects")
            and last.startswith(("• ", "- "))
            and not last.endswith((".", "!", "?"))
            and "|" not in line
            and "•" not in line
            and not line.startswith("- ")
            and not PERIOD.search(line)
        )
        if field == "skills":
            line, skill_label = re.subn(r"^[\w &/()-]{2,55}:\s*", "", line)
            categorized = categorized or bool(skill_label)
            line = re.sub(r"^[-*•▪]\s*", "", line).replace("\t", ", ")
            if not line:
                continue
            wrap = last.endswith(",") or (
                ext == ".pdf" and categorized and not skill_label and not key and not detect(line)
            )
        if parts and wrap:
            parts[-1] += " " + line
        else:
            parts.append(line)
    result.update({key: "\n".join(parts) for key, parts in chunks.items() if parts})
    explicit = listed(result.get("skills", ""))
    result["skills"] = ", ".join(dict.fromkeys(explicit + detect(text)))
    return result
