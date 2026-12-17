# Inspect master-style output for formatting, page grouping and compatibility with other resume
# and letter layouts.
from io import BytesIO

import pytest
from docx import Document
from docx.enum.text import WD_ALIGN_PARAGRAPH
from pypdf import PdfReader

from server.export import export
from server.jobs import Job, Settings
from server.materials import Options, compose
from server.profile import Profile


def sample(kind="Resume", **options):
    person = Profile(
        name="Jordan Example",
        email="jordan@example.org",
        location="Boston, MA",
        summary="Open to relocate nationwide\nExperienced administrator.",
        skills="PowerShell, DNS, Active Directory",
        experience="Lead | Example Company\nBoston, MA • June 2022 – Present\n- Improved ticket handling.",
        projects="Office rollout\nConfigured office\nworkstations.\nSkills Used: Windows.",
        education="BS in Technology | Example College\nBoston, MA • May 2019",
        verified=True,
    )
    job = Job(title="IT Specialist", company="Example Systems", skills="DNS")
    return compose(
        person.model_dump(),
        job.model_dump(),
        Settings().model_dump(),
        Options(kind=kind, **options),
    )


@pytest.mark.parametrize("kind", ["Resume", "Federal resume"])
def test_master_styles(kind):
    d = sample(kind)
    assert d["template"] == "Master"
    if kind == "Resume":
        assert d["text"].splitlines()[3] == "PROFESSIONAL SUMMARY"
        assert "Example Systems" not in d["text"]
    else:
        assert "TARGET ANNOUNCEMENT\nIT Specialist" in d["text"]
    assert d["text"].splitlines()[1].endswith("Open to relocate nationwide")
    assert "Configured office workstations." in d["text"]
    word = Document(BytesIO(export(d, "docx")))
    assert word.paragraphs[0].alignment == WD_ALIGN_PARAGRAPH.CENTER
    assert word.paragraphs[1].alignment == WD_ALIGN_PARAGRAPH.CENTER
    assert str(word.paragraphs[0].runs[0].font.color.rgb) == "1F4E79"
    assert word._element.xml.count("<w:pBdr>") >= 5
    assert "PAGE" in word.sections[0].footer._element.xml
    lead = next(p for p in word.paragraphs if p.text.startswith("Lead"))
    assert lead.runs[0].bold and not lead.runs[1].bold
    assert next(p for p in word.paragraphs if "June 2022" in p.text).runs[0].italic
    pdf = PdfReader(BytesIO(export(d, "pdf")))
    assert len(pdf.pages) == 1
    body = pdf.pages[0].extract_text()
    if kind == "Resume":
        assert "IT Specialist" not in body and "Example Systems" not in body
        assert word.paragraphs[2].text == "PROFESSIONAL SUMMARY"
    assert "Networking & Security Tools:" in body and "BS in Technology" in body
    assert b" l S" in pdf.pages[0].get_contents().get_data()
    assert export(d, "txt").decode() == d["text"]


def test_master_keeps_role_with_bullets():
    draft = sample()
    draft["text"] = (
        "Jordan Example\n\nEXPERIENCE\nFirst | Company\n"
        + ("- First duty\n" * 47)
        + "Second | Other\nMay 2024 – Present\n"
        + ("- Second duty\n" * 10)
    )
    pdf = PdfReader(BytesIO(export(draft, "pdf")))
    assert len(pdf.pages) == 2
    assert "Second" not in pdf.pages[0].extract_text()
    page = pdf.pages[1].extract_text()
    assert "PROFESSIONAL EXPERIENCE (CONTINUED)" in page
    assert "Second" in page and page.count("Second duty") == 10


def test_existing_styles_and_letters():
    assert sample("Cover letter")["template"] == "Modern"
    for template in ["Modern", "Classic"]:
        d = sample(template=template)
        assert d["template"] == template
        assert "w:pBdr" not in Document(BytesIO(export(d, "docx")))._element.xml
