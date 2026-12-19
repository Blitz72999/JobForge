# Check resume import and saved versions with troublesome text extraction cases such as page
# headers and wrapped bullets.
from server.db import Session, add, migrate, rows
from server.profile import parse_resume


def test_import_and_versions():
    migrate()
    raw = b"Test Person\nt@example.com\nExperience\nHelpdesk\nSkills: TCP/IP"
    parsed = parse_resume("resume.txt", raw)
    assert (
        parsed["experience"] == "Helpdesk"
        and parsed["skills"] == "TCP/IP, Help Desk"
        and parsed["email"] == "t@example.com"
    )
    with Session.begin() as db:
        add(db, "file", {}, data=raw)
        add(db, "profile", parsed)
        add(db, "profile", dict(parsed, name="New"))
    with Session.begin() as db:
        assert rows(db, "file").first().data == raw
        assert [r.body["name"] for r in rows(db, "profile")] == ["New", "Test Person"]


def test_page_headers_and_wrapped_actions():
    import io

    from reportlab.pdfgen.canvas import Canvas

    doc = io.BytesIO()
    pdf = Canvas(doc)
    for page, lines in enumerate(
        [
            [
                "Taylor Example",
                "Skills",
                "Identity: DNS, Linux",
                "Platforms: Example Office",
                "Suite, Calendar",
                "Professional Experience",
                "• Managed systems for multiple",
                "business locations.",
            ],
            [
                "Professional Experience (Continued)",
                "Notable Projects",
                "Network rollout",
                "Education",
                "College",
                "Certification(s)",
                "Security+",
            ],
        ],
        1,
    ):
        for i, line in enumerate([f"Taylor | Systems || {page}", *lines]):
            pdf.drawString(32, 745 - 18 * i, line)
        pdf.showPage()
    pdf.save()
    data = parse_resume("fixture.pdf", doc.getvalue())
    assert data["name"] == "Taylor Example" and data["skills"].startswith("DNS, Linux")
    assert "Example Office Suite, Calendar" in data["skills"]
    assert "multiple business locations." in data["experience"]
    assert data["projects"] == "Network rollout" and data["certifications"] == "Security+"


# Deliberately different layouts exercise boundaries before skill inference
# and before the extracted text is turned into Firefox autofill records.
def test_decorated_split_and_inline_headings():
    text = """Taylor Example
Career Profile ： I maintain networks.
◆ W O R K   H I S T O R Y ◆
Analyst at Example Co — 2020 - Present
• Trained staff on new equipment.
ACADEMIC
BACKGROUND
City College
B.S. in Computing
2014 – 2018
Core Skills : Fiber splicing, Linux
Certifications & Licenses — Example Certificate
References
Available upon request."""
    data = parse_resume("resume.txt", text.encode())
    assert data["summary"] == "I maintain networks."
    assert data["experience"].endswith("new equipment.")
    assert data["education"] == "City College\nB.S. in Computing\n2014 – 2018"
    assert data["skills"].startswith("Fiber splicing, Linux")
    assert data["certifications"] == "Example Certificate"
    assert data["unassigned"] == "References\nAvailable upon request."
    from server.profile import structured

    records = structured(data["experience"], data["education"])
    assert records["roles"][0].employer == "Example Co"
    assert records["schools"][0].school == "City College"
    assert records["schools"][0].end == "2018"


def test_headerless_and_unknown_content():
    text = """Taylor Example
I support students.
DNS, Linux, SQL
Analyst | Example Co | 2020 - Present
- I use my skills and experience in education.
Example College
Bachelor of Science in Computing"""
    data = parse_resume("resume.txt", text.encode())
    assert data["summary"] == "I support students."
    assert data["skills"].startswith("DNS, Linux, SQL")
    assert data["experience"].startswith("Analyst") and data["experience"].endswith("education.")
    assert data["education"].startswith("Example College")
    data = parse_resume("resume.txt", b"Taylor Example\nOTHER ACTIVITIES\nCommunity member")
    assert not data.get("summary") and "Community member" in data["unassigned"]


def test_word_table_order_and_columns():
    import io

    from docx import Document

    f = io.BytesIO()
    doc = Document()
    doc.add_paragraph("Taylor Example")
    doc.add_paragraph("About Me: I support schools.")
    table = doc.add_table(3, 2)
    for row, values in zip(
        table.rows,
        [
            ("Core Skills", "Relevant Experience"),
            ("DNS", "Analyst | Example Co"),
            ("Fiber splicing", "Managed accounts."),
        ],
    ):
        for cell, value in zip(row.cells, values):
            cell.text = value
    doc.add_paragraph("Education & Training")
    doc.add_paragraph("Example College")
    doc.save(f)
    data = parse_resume("resume.docx", f.getvalue())
    assert data["skills"].startswith("DNS, Fiber splicing")
    assert data["experience"] == "Analyst | Example Co\nManaged accounts."
    assert data["education"] == "Example College"
    assert data["summary"] == "I support schools."


def test_interleaved_pdf_columns():
    import io

    from reportlab.pdfgen.canvas import Canvas

    f = io.BytesIO()
    pdf = Canvas(f)
    pdf.drawString(30, 760, "Taylor Example")
    rows = [
        ("Core Skills", "About Me"),
        ("DNS", "I support schools."),
        ("Education", "Work Experience"),
        ("Example College", "Analyst | Example Co"),
    ]
    for i, (a, b) in enumerate(rows):
        pdf.drawString(30, 720 - i * 20, a)
        pdf.drawString(280, 720 - i * 20, b)
    pdf.save()
    data = parse_resume("resume.pdf", f.getvalue())
    assert data["name"] == "Taylor Example"
    assert data["summary"] == "I support schools."
    assert data["experience"] == "Analyst | Example Co"
    assert data["education"] == "Example College"
    assert data["skills"] == "DNS"


def test_reparse_is_read_only():
    from fastapi.testclient import TestClient

    from server.main import app

    with TestClient(app, base_url="http://localhost:3000") as client:
        client.get("/")
        client.headers["X-JobForge"] = "1"
        raw = b"Taylor Example\nWork History\nAnalyst | Example Co\nEducation\nExample College | BS"
        parsed = client.post("/api/import", files={"file": ("resume.txt", raw)}).json()
        client.post(
            "/api/profile", json=dict(parsed, verified=True, experience="My correction")
        ).raise_for_status()
        original = parsed["original"]
        assert client.post(f"/api/reparse/{original}").json() == parsed
        state = client.get("/api/state").json()
        assert len(state["profiles"]) == len(state["files"]) == 1
        assert state["profiles"][0]["experience"] == "My correction"
        assert client.get(f"/api/original/{original}").content == raw


def test_flattened_headings_and_contact_line():
    text = """Taylor Example | t@example.org
SUMMARY: I support schools. WORK HISTORY: Analyst | Test University | 2020 - 2022 EDUCATION: City College SKILLS: DNS, Azure
TECHNICAL PROJECTS Campus network"""
    data = parse_resume("resume.txt", text.encode())
    assert data["name"] == "Taylor Example" and data["email"] == "t@example.org"
    assert data["summary"] == "I support schools."
    assert data["experience"] == "Analyst | Test University | 2020 - 2022"
    assert data["education"] == "City College"
    assert data["skills"].startswith("DNS, Azure")
    assert data["projects"] == "Campus network"
