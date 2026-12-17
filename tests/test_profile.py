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
