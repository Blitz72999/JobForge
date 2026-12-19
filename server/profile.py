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
        if current and record.end and len(parts) < 2 and not DEGREE.match(heading):
            current.start, current.end = record.start, record.end
            current.location = heading
            continue
        if not parts:
            continue
        if DEGREE.match(parts[0]):
            degree = parts[0]
            record.school = parts[1] if len(parts) > 1 else ""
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


SECTIONS = {
    "professional experience": "experience",
    "experience": "experience",
    "work experience": "experience",
    "employment history": "experience",
    "work history": "experience",
    "skills": "skills",
    "technical skills": "skills",
    "core competencies": "skills",
    "education": "education",
    "certifications": "certifications",
    "projects": "projects",
    "notable projects": "projects",
    "certification(s)": "certifications",
    "professional experience (continued)": "experience",
    "summary": "summary",
    "professional summary": "summary",
    "security clearance": "clearance",
    "contact": "summary",
}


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
            doc = Document(stream)
            text = "\n".join(
                [p.text for p in doc.paragraphs]
                + [cell.text for t in doc.tables for r in t.rows for cell in r.cells]
            )
        elif ext == ".pdf":
            reader = PdfReader(stream)
            if len(reader.pages) > 30:
                raise ValueError()
            text = "\n".join(p.extract_text() or "" for p in reader.pages)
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
    lines = [x.strip() for x in text.splitlines() if x.strip()]
    if ext == ".pdf":
        lines = [re.sub(r"^\x7f ", "• ", x) for x in lines]
        lines = [x for x in lines if not re.search(r"\|\s*\|\s*\d+$", x)] or lines
    result = {"name": lines[0][:140]}
    section = "summary"
    categorized = False
    for line in lines[1:]:
        key, _, value = line.partition(":")
        if key.lower() in SECTIONS:
            section = SECTIONS[key.lower()]
            line = value.strip()
        if section == "skills":
            line, skill_label = re.subn(r"^[\w &/()-]{2,55}:\s*", "", line)
            categorized = categorized or bool(skill_label)
        if section == "summary":
            if (
                "@" in line
                and "|" in line
                and re.fullmatch(r"[^|]+, [A-Z]{2}(?: \d{5})?", line.split("|")[0].strip())
            ):
                result["location"], line = map(str.strip, line.split("|", 1))
            for label, pattern in [
                ("email", r"[\w.+-]+@[\w.-]+\.[a-zA-Z]+"),
                ("phone", r"(?:\+?1[-. ]?)?\(?\d{3}\)?[-. ]?\d{3}[-. ]?\d{4}"),
                ("links", r"(?:https?://|(?:www\.)?linkedin\.com/)\S+"),
            ]:
                if m := re.search(pattern, line):
                    result[label] = m[0]
                    line = line.replace(m[0], "").strip(" |,")
        if line:
            previous = result.get(section, "")
            last = previous.split("\n")[-1]
            wrap = (
                ext == ".pdf"
                and section in ("experience", "projects")
                and last.startswith(("• ", "- "))
                and not last.endswith((".", "!", "?"))
                and "|" not in line
                and "•" not in line
                and not line.startswith("- ")
            )
            if section == "skills" and (
                previous.endswith(",") or (ext == ".pdf" and categorized and not skill_label)
            ):
                wrap = True
            result[section] = (previous + (" " if wrap else "\n") + line).strip()
    explicit = listed(result.get("skills", ""))
    result["skills"] = ", ".join(dict.fromkeys(explicit + detect(text)))
    return result
