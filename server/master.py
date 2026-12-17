# Renders the master template using shared style values and bundled Carlito fonts. The browser
# counterpart is masterLayout.ts.
"""Master resume layout. Render the reviewed draft without consulting the current profile."""

import json
import re
from dataclasses import dataclass
from io import BytesIO
from pathlib import Path

from docx import Document
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Pt, RGBColor
from fastapi import HTTPException
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.pdfgen.canvas import Canvas

THEME = json.loads(Path(__file__).with_name("resume_style.json").read_text())
STYLE = THEME["styles"]
for face in ("Regular", "Bold", "Italic"):
    pdfmetrics.registerFont(
        TTFont(face, str(Path(__file__).with_name("fonts") / f"Carlito-{face}.ttf"))
    )

CENTER = {"name", "contact", "target", "footer"}
EXPERIENCE = {"PROFESSIONAL EXPERIENCE", "RELEVANT EMPLOYMENT"}


def skill_rows(line):
    if ":" in line:
        label, _, rest = line.partition(":")
        return [("skill", label + ":", rest.strip())]
    groups = {}
    for skill in map(str.strip, line.split(",")):
        if not skill:
            continue
        key = next(
            (
                label
                for label, pattern in THEME["skills"].items()
                if re.search(pattern, skill, re.I)
            ),
            "Additional skills",
        )
        groups.setdefault(key, []).append(skill)
    return [("skill", k + ":", ", ".join(v)) for k, v in groups.items()]


# Interpret the draft as styled blocks so headings, skills and experience can be placed
# differently on the page.
def paragraphs(text):
    """Detect only known sections. Keep unrecognized and user-edited lines intact."""
    lines = text.strip().splitlines()
    if not lines:
        raise HTTPException(422, "Draft cannot be empty.")
    yield "name", lines[0].strip(), ""
    section = ""
    first = True
    contact = True
    for i, raw in enumerate(lines[1:], 1):
        line = raw.strip()
        if not line:
            contact = False
            first = True
            continue
        if line in THEME["headings"]:
            section = THEME["headings"][line]
            yield "heading", section, ""
            first = True
            continue
        if line in ("TARGET POSITION", "TARGET ANNOUNCEMENT"):
            section = "target"
            continue
        if re.match(r"^[-•*]\s+", line):
            yield "bullet", "• " + line[1:].strip(), ""
        elif (
            not section
            and contact
            and (
                i <= 3 and ("@" in line or "|" in line or re.search(r"\d|linkedin|https?://", line))
            )
        ):
            yield "contact", line, ""
        elif section == "target":
            yield "target", line, ""
        elif section == "TECHNICAL SKILLS":
            yield from skill_rows(line)
        elif (
            section in EXPERIENCE | {"EDUCATION"}
            and re.search(r"\b(?:19|20)\d\d\b", line)
            and "|" not in line
        ):
            yield "date", line, ""
        elif section == "NOTABLE PROJECTS" and line.lower().startswith("skills used:"):
            yield "note", line, ""
        elif (
            section in EXPERIENCE | {"EDUCATION", "CERTIFICATION(S)"}
            and "|" in line
            and ":" not in line.split("|")[0]
        ) or (section == "NOTABLE PROJECTS" and first and len(line) < 100):
            head, sep, tail = line.partition("|")
            yield "title", head.strip(), (sep + " " + tail.strip()) if sep else ""
        elif (
            section in EXPERIENCE
            and i + 1 < len(lines)
            and re.match(r"^[-•*]\s+", lines[i + 1])
            and len(line) < 100
        ):
            yield "title", line, ""
        else:
            yield "body", line, ""
        first = False


@dataclass
class Block:
    kind: str
    before: float
    step: float
    lines: list

    @property
    def height(self):
        return self.before + self.step * len(self.lines) + (4 if self.kind == "heading" else 0)


def measure(text, kind):
    face, size, *_ = STYLE[kind]
    return pdfmetrics.stringWidth(text, face, size)


# Measure text with the chosen font so a long bullet can wrap without losing its indentation.
def wrap(kind, head, tail, compact):
    _, _, _, step, before = STYLE[kind]
    width = 516 - (12 if kind == "bullet" else 0)
    lines = []
    row = []
    used = 0
    for value, style in ((head, kind), (tail, "body")):
        for word in value.split():
            size = measure(word, style)
            if size > width:
                raise HTTPException(422, "Split very long words or links before export.")
            if row and used + measure(" ", style) + size > width:
                lines.append(row)
                row = []
                used = 0
            piece = (" " if row else "") + word
            used += measure(piece, style)
            if row and row[-1][1] == style:
                row[-1] = (row[-1][0] + piece, style)
            else:
                row.append((piece, style))
    if row:
        lines.append(row)
    return Block(kind, max(0, before - compact), step - (compact if step == 12 else 0), lines)


# Group related lines before moving to the next page. Keep an experience heading with the
# beginning of its supporting content.
def paginate(items, compact):
    blocks = [wrap(*row, compact) for row in items]
    pages = [[]]
    used = 0
    section = ""
    for i, b in enumerate(blocks):
        if b.kind == "heading":
            section = b.lines[0][0][0]
        # Reserve a section's first paragraph, or a role, its dates and first bullet.
        required = b.height
        for n in blocks[i + 1 : i + 5]:
            if n.kind == "heading" or b.kind not in {"heading", "title", "date"}:
                break
            required += n.height
            if n.kind not in {"title", "date"}:
                break
        # Keep short employment, project and degree entries together where possible.
        if b.kind == "title" and i and blocks[i - 1].kind != "heading" and not compact:
            entry = b.height
            for part in blocks[i + 1 : i + 18]:
                if part.kind in {"title", "heading"}:
                    break
                entry += part.height
            if entry <= 180:
                required = entry
        if used and used + required > 710:
            pages.append([])
            used = 0
            if b.kind != "heading" and section in EXPERIENCE:
                cont = wrap("heading", section + " (CONTINUED)", "", compact)
                pages[-1].append(cont)
                used = cont.height
        if used + b.height > 710:
            raise HTTPException(422, "Break a very long paragraph into shorter lines.")
        pages[-1].append(b)
        used += b.height
    return pages


# Draw the positioned blocks on a PDF canvas using the same measurements that determined the
# page breaks.
def pdf_bytes(pages, footer):
    stream = BytesIO()
    doc = Canvas(stream, pagesize=(612, 792))
    for page_num, page in enumerate(pages, 1):
        y = 759
        for b in [*page, wrap("footer", f"{footer}  ||  {page_num}", "", 0)]:
            y = (30 if b.kind == "footer" else y) - b.before
            for i, runs in enumerate(b.lines):
                y -= b.step
                x = (612 - sum(measure(*r) for r in runs)) / 2 if b.kind in CENTER else 45
                if b.kind == "bullet" and i:
                    x += measure("• ", "bullet")
                for text, kind in runs:
                    face, size, color, *_ = STYLE[kind]
                    doc.setFont(face, size)
                    doc.setFillColor("#" + color)
                    doc.drawString(x, y + 2, text)
                    x += measure(text, kind)
            if b.kind == "heading":
                doc.setStrokeColor("#" + STYLE["heading"][2])
                doc.setLineWidth(0.8)
                doc.line(45, y - 1.5, 567, y - 1.5)
                y -= 4
        doc.showPage()
    doc.save()
    return stream.getvalue()


def xml(tag, **attrs):
    el = OxmlElement("w:" + tag)
    for k, v in attrs.items():
        el.set(qn("w:" + k), v)
    return el


def word_run(p, text, style):
    face, size, color, *_ = STYLE[style]
    r = p.add_run(text)
    r.font.name = "Calibri"
    r.font.size = Pt(size)
    r.bold = face == "Bold"
    r.italic = face == "Italic"
    r.font.color.rgb = RGBColor.from_string(color)
    return r


# Build a Word package with paragraph styling and explicit page breaks. Font substitution can
# still change layout in Word.
def docx_bytes(pages, footer):
    stream = BytesIO()
    doc = Document()
    sec = doc.sections[0]
    sec.page_width, sec.page_height = Pt(612), Pt(792)
    sec.top_margin = Pt(33)
    sec.bottom_margin = Pt(38)
    sec.left_margin = sec.right_margin = Pt(45)
    sec.footer_distance = Pt(16)
    foot = sec.footer.paragraphs[0]
    foot.style = doc.styles["Normal"]
    foot.alignment = WD_ALIGN_PARAGRAPH.CENTER
    foot.paragraph_format.space_after = Pt(0)
    word_run(foot, footer + "  ||  ", "footer")
    run = word_run(foot, "", "footer")._r
    run.append(xml("fldChar", fldCharType="begin"))
    code = xml("instrText")
    code.text = "PAGE"
    run.append(code)
    run.append(xml("fldChar", fldCharType="separate"))
    word_run(foot, "1", "footer")
    word_run(foot, "", "footer")._r.append(xml("fldChar", fldCharType="end"))
    for n, page in enumerate(pages):
        for i, b in enumerate(page):
            p = doc.add_paragraph()
            pf = p.paragraph_format
            pf.page_break_before = bool(n and i == 0)
            pf.space_before = Pt(b.before)
            pf.space_after = Pt(4 if b.kind == "heading" else 0)
            pf.line_spacing = Pt(b.step)
            if b.kind in CENTER:
                p.alignment = WD_ALIGN_PARAGRAPH.CENTER
            if b.kind == "heading":
                border = xml("pBdr")
                border.append(
                    xml("bottom", val="single", sz="6", space="1", color=STYLE["heading"][2])
                )
                p._p.get_or_add_pPr().insert_element_before(border, "w:spacing")
            if b.kind == "bullet":
                pf.left_indent = Pt(7)
                pf.first_line_indent = Pt(-7)
            for k, row in enumerate(b.lines):
                if k:
                    p.runs[-1].add_break()
                for text, style in row:
                    word_run(p, text, style)
    doc.save(stream)
    return stream.getvalue()


# Prepare the layout once, then select the format-specific writer requested by export.py.
def render(d, fmt):
    items = list(paragraphs(d["text"]))
    limit = min(d["pages"], 2 if d["kind"] == "Federal resume" else 5)
    for compact in (0, 0.5, 1):
        pages = paginate(items, compact)
        if len(pages) <= limit:
            break
    if len(pages) > limit:
        raise HTTPException(
            422, f"Draft needs {len(pages)} pages. Shorten it to fit the {limit}-page limit."
        )
    name = items[0][1].split()
    role = next((head for kind, head, _ in items if kind == "target"), "").split(" at ")[0]
    footer = "  |  ".join(
        filter(None, [" ".join([name[0], name[-1]] if len(name) > 1 else name), role])
    )
    if measure(footer, "footer") > 465:
        footer = " ".join(name)[:60]
    if fmt == "pdf":
        return pdf_bytes(pages, footer)
    if fmt == "docx":
        return docx_bytes(pages, footer)
    if fmt == "txt":
        return d["text"].encode()
    raise HTTPException(404, "Format unavailable")
