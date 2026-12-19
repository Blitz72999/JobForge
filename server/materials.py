# Combines verified facts, a selected job and document options. Studio and package generation
# share compose(), while workflow handles persistence.
import re
import time
from functools import lru_cache
from typing import Literal

from pydantic import Field, model_validator

from .ai import rank
from .jobs import overlap
from .letter import discovery_source, letter
from .profile import Input
from .semantic import encode, similarity
from .skills import listed
from .tailoring import suggest
from .writer import write


class Options(Input):
    kind: Literal["Resume", "Federal resume", "Cover letter"] = "Resume"
    mode: Literal["Conservative", "Balanced", "Aggressive"] = "Balanced"
    tone: Literal[
        "Professional", "Concise", "Technical", "Formal federal", "Conversational", "Confident"
    ] = "Professional"
    template: Literal["Classic", "Modern", "Master"] = "Master"
    pages: int = Field(2, ge=1, le=5)

    @model_validator(mode="after")
    def letter_style(self):
        if self.kind == "Cover letter" and self.template == "Master":
            self.template = "Modern"
        return self


# Manual packages and the unattended queue share the same saved preference.
# A studio selection can override the tone without overwriting this setting.
def default_tone(settings, fed):
    tone = settings.get("letterTone", "Automatic")
    return ("Formal federal" if fed else "Professional") if tone == "Automatic" else tone


def lines(text):
    return [line.strip().lstrip("•- ") for line in text.splitlines() if line.strip()]


# Build a question or job query, ask for optional evidence indices and score the text against
# weighted criteria with Model2Vec.
def ordered(p, j, s, question=""):
    facts = lines(
        "\n".join(
            p.get(k, "")
            for k in [
                "experience",
                "projects",
                "achievements",
                "summary",
                "certifications",
                "education",
                "skills",
                "federal",
            ]
        )
    )
    query = (
        question
        + "\n"
        + "\n".join(
            j.get(k, "")
            for k in ["title", "required", "specialized", "skills", "preferred", "description"]
        )
    )
    indexes, method = rank(facts, query, s)
    selected = [facts[i] for i in indexes]

    criteria = [
        j.get(k, "") for k in ["required", "specialized", "skills", "preferred", "description"]
    ]
    goals = [
        (weight, encode(text))
        for weight, text in zip([1, 0.98, 0.95, 0.55, 0.65], criteria)
        if text.strip()
    ]
    if question:
        goals.append((1, encode(question)))
    if not method.startswith("Ollama") or "unavailable" in method:
        method = (
            "Local AI · Model2Vec" if not s.get("model") else "Ollama unavailable · local Model2Vec"
        )
    else:
        method += " + Model2Vec"

    @lru_cache(256)
    def score(x):
        if x in selected:
            return 10 - selected.index(x) / 20
        v = encode(x)
        relevance = max((w * similarity(v, vec) for w, vec in goals), default=0)
        return overlap(x, query) + max(0, relevance)

    return sorted(facts, key=score, reverse=True), score, method


def block(heading, content):
    return heading.upper() + "\n" + content.strip() if content.strip() else ""


# Keep a project heading attached to its description when selecting or ordering examples.
def project_blocks(text):
    """Keep wrapped lines with their project unless a boundary is explicit."""
    groups = []
    pending = []
    for raw in text.splitlines():
        line = raw.strip()
        if line:
            pending.append(line)
        if not line or (line.lower().startswith("skills used:") and line.endswith(".")):
            if pending:
                groups.append("\n".join(pending))
                pending = []
    if pending:
        groups.append("\n".join(pending))
    return groups


def flow_project(text):
    rows = text.splitlines()
    if len(rows) < 2:
        return text
    if any(re.match(r"^[-•*]\s", x) for x in rows) or not rows[-1].lower().startswith(
        "skills used:"
    ):
        return text
    body = re.sub(r"(?<=\w)-\n(?=[a-z])", "-", "\n".join(rows[1:-1])).replace("\n", " ")
    return "\n".join(filter(None, [rows[0], body, rows[-1]]))


# Arrange experience for the selected format while keeping role context with the duties it
# describes.
def work(text, score, mode):
    # Keep employment headers and dates attached to their own bullet lists.
    out = []
    for group in re.split(r"\n\s*\n", text.strip()):
        entry = []
        pending = []
        for line in [*group.splitlines(), ""]:
            if re.match(r"^\s*[-•*]\s", line):
                pending.append(line.strip())
            else:
                if mode != "Conservative":
                    pending.sort(key=lambda x: score(x[2:]), reverse=True)
                entry.extend(pending)
                pending = []
                if line:
                    entry.append(line)
        out.append("\n".join(entry))
    return "\n\n".join(out)


# Choose the local writing path from document kind and tailoring mode. Return editable text,
# evidence and warnings to the caller before any revision is saved.
def compose(p, j, s, opt, *, retry_ollama=False):
    start = time.monotonic()
    diagnostics = {}
    writing = bool(s.get("model")) and (opt.kind == "Cover letter" or opt.mode != "Conservative")
    facts, score, method = ordered(p, j, dict(s, model="") if writing else s)
    # For letters, select the strongest distinct examples before asking
    # Ollama to write. Resume generation still uses the full profile.
    result = (
        write(s, p, j, opt, score, diagnostics=diagnostics)
        if writing and opt.kind != "Cover letter"
        else None
    )
    # Distinguish locally ranked template prose from Ollama-written prose.
    if opt.kind == "Cover letter" and not writing:
        method = "Local template · Model2Vec evidence ranking"
    if writing and opt.kind != "Cover letter":
        method = "Ollama · " + s["model"] if result else "Local template · Resume summary"
    suggestions = suggest(p, j, s, opt, score)
    if suggestions and not result:
        method = "Local summary template · Bullet suggestions by Ollama · " + s["model"]
    requested = listed(j["skills"])
    skills = sorted(listed(p["skills"]), key=score, reverse=True)
    requested_keys = {x.casefold() for x in requested}
    skill_keys = {x.casefold() for x in skills}
    # Preserve the selected letter layout. Automatic chooses the federal
    # style for agency jobs. A per-letter style override remains explicit.
    fed = opt.kind == "Federal resume" or (
        opt.kind == "Cover letter" and opt.tone == "Formal federal"
    )
    heading = " · ".join(
        x for x in [j["title"], j.get("series"), j.get("grade"), j.get("requisition")] if x
    )
    focus = [x for x in skills if x.casefold() in requested_keys][:5]
    skills.sort(key=lambda x: x.casefold() not in requested_keys)
    unsupported = [x for x in requested if x.casefold() not in skill_keys]
    contact = "\n".join(
        filter(
            None,
            [
                p["name"],
                "  |  ".join(filter(None, [p["email"], p["phone"], p["location"]])),
                p["links"],
            ],
        )
    )
    if opt.template == "Master":
        parts = [p["location"], p["phone"], p["email"], p["links"]]
        if re.match(r"^(?:willing|open) to relocate[^\n]*$", p["summary"].split("\n")[0], re.I):
            relocation, _, summary = p["summary"].partition("\n")
            p = dict(p, summary=summary)
            parts.append(relocation)
        contact = "\n".join(filter(None, [p["name"], "  |  ".join(filter(None, parts))]))
    target = j["title"] + " at " + j["company"]
    if opt.kind == "Cover letter":
        history = set(
            lines(
                "\n".join(
                    [
                        p["experience"],
                        p["projects"],
                        p.get("achievements", ""),
                        p["summary"],
                        p["federal"] if fed else "",
                    ]
                )
            )
        )
        paragraphs, facts = letter(
            p, j, opt.tone, heading, focus, [f for f in facts if f in history], federal=fed
        )
        if writing:
            # A template's grammar and keyword rules are not a complete
            # measure of transferable experience. Only widen the evidence
            # pool on a miss or an explicit retry. The template stays intact.
            broaden = retry_ollama or not facts
            diagnostics["broaderReview"] = broaden
            result = write(
                s, p, j, opt, score, selected=set(facts), broaden=broaden, diagnostics=diagnostics
            )
            method = "Ollama · " + s["model"] if result else "Local template · Cover letter"
        if result:
            body, facts = result
            paragraphs = [*paragraphs[: 2 if fed else 1], *body, paragraphs[-1]]
    else:
        projects = sorted(project_blocks(p["projects"]), key=score, reverse=True)
        summary = p["summary"]
        if opt.mode != "Conservative":
            summary = (
                "Relevant background in " + ", ".join(focus[:3]) + ".\n" if focus else ""
            ) + summary
            if focus and opt.mode == "Aggressive" and projects and "\n" not in projects[0]:
                summary += "\n" + projects[0]
        if result:
            body, facts = result
            summary = body[0]
        if opt.template == "Master":
            summary = " ".join(summary.splitlines())
            projects = [flow_project(item) for item in projects]
        paragraphs = [
            block("Target announcement", heading)
            if fed
            else block("Target position", target)
            if opt.template != "Master"
            else "",
            block("Qualifications summary" if fed else "Professional summary", summary),
            block("Technical skills", ", ".join(skills)),
            block(
                "Relevant employment" if fed else "Experience",
                work(p["experience"], score, opt.mode),
            ),
        ]
        if opt.kind == "Federal resume":
            paragraphs.extend(
                [
                    block("Federal employment details", p["federal"]),
                    block("Hiring eligibility", p["eligibility"]),
                    block("Clearance", p["clearance"]),
                ]
            )
        paragraphs.extend(
            [
                block("Projects", "\n\n".join(projects)),
                block("Education", p["education"]),
                block("Certifications", p["certifications"]),
            ]
        )
    return dict(
        text="\n\n".join(filter(None, [contact, *paragraphs])),
        elapsedSeconds=round(time.monotonic() - start, 1),
        writingModel=s.get("model", "") if writing else "",
        method=method,
        unsupported=unsupported,
        evidence=facts if result else facts[:6],
        focus=focus,
        checks=(
            checks(p)
            if opt.kind == "Federal resume"
            else ["Confirm the announcement number and agency instructions before sending."]
            if fed
            else []
        )
        + (
            ["Add a verified example of relevant work before sending this letter."]
            if opt.kind == "Cover letter" and not facts
            else []
        )
        + (
            ["Add where you found this opening before sending."]
            if opt.kind == "Cover letter" and not discovery_source(j)
            else []
        ),
        generated=bool(result),
        **diagnostics,
        suggestions=suggestions,
        approved=False,
        **opt.model_dump(),
    )


# Use explicit profile fields for common questions and look up related verified evidence for
# other prompts.
def answer(p, j, q, s):
    if re.search("salary|compensation", q, re.IGNORECASE):
        return p["salary"]
    if re.search("start date|available|availability", q, re.IGNORECASE):
        return p["availability"]
    if re.search(
        "relocat|sponsor|citizen|clearance|disabil|veteran|ethnic|gender|convict|authoriz|attest|certify|agree",
        q,
        re.IGNORECASE,
    ):
        return ""
    facts, score, _ = ordered(p, j, s, q)
    lead = (
        ("I’m interested in the " + j["title"] + " role at " + j["company"] + ". ")
        if j and "interest" in q.lower()
        else ""
    )
    return lead + " ".join(f for f in facts[:2] if score(f) > 0)


# Surface missing federal details for review before the user exports the document.
def checks(p):
    history = p["experience"] + "\n" + p["federal"]
    warnings = []
    if not p["email"] or not p["phone"]:
        warnings.append("Verify your email and phone number.")
    if not re.search(r"\d+\s*(hours|hrs)", history, re.I):
        warnings.append("Include hours per week for each relevant position.")
    if not re.search(r"\d{1,2}/\d{4}|[A-Za-z]{3,9}\s+\d{4}", history):
        warnings.append("Include start and end months and years for each role.")
    return warnings
