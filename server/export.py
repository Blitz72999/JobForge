# Produces downloadable bytes from a saved draft. Master resumes use master.py while other
# formats share the page calculations here.
from io import BytesIO
from pathlib import Path

from docx import Document
from docx.shared import Pt, RGBColor
from fastapi import HTTPException
from reportlab.lib.utils import simpleSplit
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.pdfgen.canvas import Canvas

fontpath = next(
    (
        p
        for p in (
            Path("C:/Windows/Fonts/arial.ttf"),
            Path("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"),
        )
        if p.exists()
    ),
    None,
)
FONT = "Helvetica"
if fontpath:
    pdfmetrics.registerFont(TTFont("Body", str(fontpath)))
    FONT = "Body"


# Wrap lines to the printable width and count page breaks before writing the export. A long
# unbreakable word needs user correction.
def layout(text):
    result = [[]]
    height = 0
    for i, line in enumerate(text.splitlines()):
        title = line.isupper() and len(line) < 45
        size = 17 if i == 0 else 11 if title else 10
        for word in line.split():
            if pdfmetrics.stringWidth(word, FONT, size) > 496:
                raise HTTPException(422, "Split very long words or links before export.")
        for part in simpleSplit(line, FONT, size, 490) or [""]:
            step = size + 4 if part else 8
            if height + step > 670:
                result.append([])
                height = 0
            result[-1].append((part, size, step, title or i == 0))
            height += step
    return result


# Route by template and output format. Enforce the page limit before emitting a partial
# document.
def export(d, fmt):
    if d["template"] == "Master" and d["kind"] != "Cover letter":
        from .master import render

        return render(d, fmt)
    pages = layout(d["text"])
    limit = min(d["pages"], 2 if d["kind"] == "Federal resume" else 5)
    if len(pages) > limit:
        raise HTTPException(
            422, f"Draft needs {len(pages)} pages. Shorten it to fit the {limit}-page limit."
        )
    out = BytesIO()
    color = "124D62" if d["template"] == "Modern" else "121212"
    if fmt == "txt":
        return "\n\f\n".join("\n".join(line[0] for line in page) for page in pages).encode()
    if fmt == "docx":
        doc = Document()
        sec = doc.sections[0]
        sec.page_width, sec.page_height = Pt(612), Pt(792)
        sec.top_margin = sec.bottom_margin = sec.left_margin = sec.right_margin = Pt(42)
        for n, page in enumerate(pages):
            for i, (line, size, step, title) in enumerate(page):
                p = doc.add_paragraph()
                pf = p.paragraph_format
                pf.page_break_before = n > 0 and i == 0
                pf.space_before = pf.space_after = Pt(0)
                pf.line_spacing = Pt(step)
                run = p.add_run(line)
                run.font.name = "Arial"
                run.font.size = Pt(size)
                run.bold = title
                if title:
                    run.font.color.rgb = RGBColor.from_string(color)
        doc.save(out)
    elif fmt == "pdf":
        pdf = Canvas(out, pagesize=(612, 792))
        for page in pages:
            y = 750
            for line, size, step, title in page:
                y -= step
                pdf.setFont(FONT, size)
                pdf.setFillColor("#" + color if title else "#121212")
                pdf.drawString(48, y, line)
            pdf.showPage()
        pdf.save()
    else:
        raise HTTPException(404, "Format unavailable")
    return out.getvalue()
