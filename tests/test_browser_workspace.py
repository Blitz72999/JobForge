# Exercise the standalone build in a browser to verify that workspace actions work without the
# Windows API.
"""Exercise the standalone offline bundle against local product fixtures only."""

import os
import shutil
from pathlib import Path
from urllib.parse import urlsplit

import pytest
from docx import Document
from playwright.sync_api import sync_playwright
from reportlab.pdfgen.canvas import Canvas

bundle = Path("work/browser-build").resolve()


@pytest.mark.skipif(
    not (bundle / "workspace.json").exists(), reason="Build standalone bundle and fixtures first"
)
def test_browser_workspace(tmp_path):
    lines = [
        "Jordan Example",
        "j@example.org",
        "Experience",
        "- Managed Linux systems for a team of forty.",
        "- Supported Windows endpoints and maintained DNS.",
    ]
    doc = Document()
    pdf = Canvas(str(tmp_path / "profile.pdf"))
    for i, line in enumerate(lines):
        doc.add_paragraph(line)
        pdf.drawString(40, 760 - i * 19, line)
    pdf.save()
    doc.save(tmp_path / "profile.docx")
    (tmp_path / "profile.txt").write_text("\n".join(lines))
    with sync_playwright() as p:
        b = (
            p.firefox.launch()
            if os.getenv("JF_FIREFOX")
            else p.chromium.launch(executable_path=shutil.which("chromium"))
        )
        page = b.new_page()
        page.set_default_timeout(5000)
        errors = []

        details = []

        def route(r):
            url = urlsplit(r.request.url)
            if url.hostname in {"api.lever.co", "api.ashbyhq.com", "api.smartrecruiters.com"}:
                headers = {"Access-Control-Allow-Origin": "*"}
                if url.hostname == "api.lever.co":
                    return r.fulfill(
                        headers=headers,
                        json=[
                            dict(
                                id="lev",
                                text="IT Support Engineer",
                                hostedUrl="https://example.org/lev",
                                categories={"location": "Remote"},
                                country="US",
                                description="Linux",
                            )
                        ],
                    )
                if url.hostname == "api.ashbyhq.com":
                    return r.fulfill(
                        headers=headers,
                        json={
                            "jobs": [
                                dict(
                                    id="ash",
                                    title="Security Engineer",
                                    jobUrl="https://example.org/ash",
                                    location="Remote US",
                                    descriptionPlain="Linux",
                                )
                            ]
                        },
                    )
                if url.query == "limit=100":
                    return r.fulfill(
                        headers=headers,
                        json={"totalFound": 2, "content": [dict(id="999", name="Accountant")]},
                    )
                if url.path.endswith("/123"):
                    details.append(1)
                    return r.fulfill(
                        headers=headers,
                        json=dict(
                            id="123", jobAd={"sections": {"qualifications": {"text": "Linux"}}}
                        ),
                    )
                assert url.query == "limit=100&offset=1"
                return r.fulfill(
                    headers=headers,
                    json={
                        "content": [
                            dict(
                                id="123",
                                name="Network Engineer",
                                location={"country": "us", "city": "Boston"},
                            )
                        ]
                    },
                )
            if url.hostname == "boards-api.greenhouse.io":
                assert r.request.method == "GET" and url.query == "content=true"
                board = url.path.split("/")[-2]
                return r.fulfill(
                    headers={"Access-Control-Allow-Origin": "*"},
                    json={
                        "jobs": [
                            {
                                "title": "IT Specialist",
                                "absolute_url": "https://example.org/" + board,
                                "content": "Linux required",
                                "id": 11,
                                "location": {
                                    "name": {
                                        "okta": "Toronto, Canada; Bellevue, Washington",
                                        "zscaler": "Remote - USA",
                                        "sentinellabs": "Bengaluru, India",
                                    }[board]
                                },
                            }
                        ]
                    },
                )
            if url.hostname != "jobforge.test" or r.request.method != "GET":
                errors.append("Unexpected network request")
                return r.abort()
            path = bundle / (url.path.strip("/") or "index.html")
            if not path.is_file():
                return r.fulfill(status=404)
            return r.fulfill(path=path)

        page.route("**/*", route)
        page.on("pageerror", lambda e: errors.append(str(e)))
        page.on("console", lambda m: print(m.text[:200]) if m.type == "error" else None)

        def click(s):
            page.get_by_text(s, exact=True).first.click()

        def fits():
            for w in [1440, 1024, 768, 390, 320]:
                page.set_viewport_size({"width": w, "height": 890})
                assert page.evaluate("document.documentElement.scrollWidth") <= w, (
                    w,
                    page.evaluate(
                        "Array.from(document.querySelectorAll('body *')).filter(x=>x.getBoundingClientRect().right>window.innerWidth+1).map(x=>x.className).slice(0,10)"
                    ),
                )
            page.set_viewport_size({"width": 1440, "height": 950})

        try:
            page.goto("https://jobforge.test/")
            page.get_by_text("Get started").wait_for()
            assert not page.locator(".jobRow").count()
            click("Private Jobs")
            fits()
            click("Add job")
            modal = page.get_by_role("dialog")
            modal.get_by_label("Job title").fill("Systems Administrator")
            modal.get_by_label("Company").fill("Fixture Inc")
            modal.get_by_label("Location", exact=True).fill("Peekskill, NY")
            modal.get_by_label("Job description").fill(
                "Linux and Kubernetes required. 4 years of experience. Full-time."
            )
            modal.get_by_role("button", name="Add job").click()
            click("Upload master resume to tailor")
            for ext in ["txt", "docx", "pdf"]:
                page.locator("input[type=file]").set_input_files(tmp_path / ("profile." + ext))
                page.get_by_text("profile." + ext, exact=False).first.wait_for()
                assert page.get_by_label("Full name").input_value() == "Jordan Example"
                assert "Linux" in page.get_by_label("Technical skills").input_value()
                assert "Kubernetes" not in page.get_by_label("Technical skills").input_value()
                page.get_by_label("Full name").fill("Change me")
            page.get_by_label("Full name").fill("Jordan Example")
            page.get_by_role("checkbox").check()
            click("Save verified version")
            page.get_by_text("Missing skill evidence · Kubernetes").wait_for()
            click("Generate Application Package")
            modal.get_by_text("0 of 2 approved").wait_for()
            assert modal.locator(".package-text").count() == 2
            fits()
            click("Review resume")
            draft = page.get_by_label("Draft", exact=True)
            assert (
                "Fixture Inc" not in draft.input_value() and "Kubernetes" not in draft.input_value()
            )
            assert "TARGET POSITION" not in draft.input_value()
            assert page.get_by_role("combobox", name="Formatting").input_value() == "Master"
            click("Preview formatted resume")
            page.get_by_role("img", name="Resume page 1").wait_for()
            for fmt in ["PDF", "DOCX"]:
                with page.expect_download() as download:
                    click(fmt)
                file = download.value.path()
                if fmt == "DOCX":
                    assert "w:pBdr" in Document(file)._element.xml
                else:
                    from pypdf import PdfReader

                    resume = PdfReader(file)
                    assert "PROFESSIONAL EXPERIENCE" in resume.pages[0].extract_text()
                    # Text extraction can pass even when a subset has lost the glyph outlines.
                    resources = resume.pages[0]["/Resources"]["/Font"]
                    embedded = set()
                    for ref in set(resources.values()):
                        desc = ref.get_object()["/DescendantFonts"][0].get_object()[
                            "/FontDescriptor"
                        ]
                        embedded.add(desc["/FontFile2"].get_data())
                    for face in ("Regular", "Bold"):
                        assert Path(f"server/fonts/Carlito-{face}.ttf").read_bytes() in embedded
            click("Review cover letter")
            assert "Linux" in draft.input_value() and "Fixture Inc" in draft.input_value()
            assert "I managed Linux systems for a team of forty." in draft.input_value()
            blocks = draft.input_value().split("\n\n")
            assert (
                len(blocks) == 6
                and "Fixture Inc" in blocks[-4]
                and "Linux" in blocks[-3]
                and "Thank" in blocks[-2]
            )
            assert "Kubernetes" not in draft.input_value() and "•" not in draft.input_value()
            click("Approve")
            page.get_by_text("Cover letter · Approved").wait_for()
            for fmt in ["PDF", "DOCX", "TXT"]:
                with page.expect_download() as download:
                    click(fmt)
                file = download.value.path()
                if fmt == "DOCX":
                    assert any("Jordan Example" in x.text for x in Document(file).paragraphs)
                if fmt == "PDF":
                    assert file.read_bytes().startswith(b"%PDF")
            click("Resume Studio")
            page.locator(".pickerRow").first.wait_for()
            fits()
            click("Document History")
            page.locator(".pickerRow").first.wait_for()
            fits()
            click("View version")
            page.wait_for_function(
                "document.querySelector('.documentLog pre')?.textContent.includes('Fixture Inc')"
            )
            click("Close preview")
            # Remove the earlier letter and current resume while keeping the approved letter.
            for kind, label in (("Cover letter", "View version"), ("Resume", "Open draft")):
                page.locator(".documentEntry").filter(has_text=kind).filter(has_text=label).locator(
                    "input[type=checkbox]"
                ).first.check()
            click("Delete selected")
            click("Confirm deletion (2)")
            page.get_by_text("2 documents deleted", exact=True).wait_for()
            page.reload()
            click("Document History")
            assert not page.locator(".documentEntry").filter(has_text="Resume").count()
            page.locator(".pickerRow").filter(has_text="Cover letter").filter(
                has_text="Open draft"
            ).click()
            page.get_by_text("Cover letter · Approved").wait_for()
            page.evaluate("""async()=>{const req=indexedDB.open("JobForgePrivate")
             await new Promise(resolve=>req.onsuccess=resolve)
             const tx=req.result.transaction("records","readwrite"), store=tx.objectStore("records")
             const read=store.get("state")
             read.onsuccess=()=>{const state=read.result;state.jobs.push({...state.jobs[0],sample:true,id:8,title:"Old sample"});store.put(state,"state")}
             await new Promise(resolve=>tx.oncomplete=resolve)}""")
            page.reload()
            click("Application Tracker")
            # Bulk writes must survive an IndexedDB reload on the standalone site.
            page.locator(".jobRow input.jobCheck").first.check()
            page.get_by_label("New job status").select_option("Archived")
            click("Update status")
            click("Confirm update (1)")
            page.get_by_text("1 job moved to Archived", exact=True).wait_for()
            page.reload()
            click("Application Tracker")
            page.get_by_label("Stage", exact=True).select_option("Archived")
            page.get_by_text("Systems Administrator", exact=True).first.wait_for()
            assert not page.get_by_text("Old sample").count()
            click("Private Jobs")
            page.get_by_label("Location", exact=True).fill("Peekskill, NY")
            page.get_by_label("Radius").fill("2")
            page.locator(".listing").first.wait_for()
            click("Reset")
            click("Private Jobs")
            page.get_by_label("Search jobs", exact=True).fill("Fixture Inc")
            page.get_by_label("Experience").select_option("Mid-level")
            page.locator(".filterGrid").get_by_label("Job type").select_option("Full-time")
            page.locator(".listingMain").click()
            modal.get_by_text("Prepare missing documents").click()
            modal.get_by_text("1 of 2 approved").wait_for()
            page.once("dialog", lambda d: d.dismiss())
            click("Generate Application Package")
            modal.get_by_text("1 of 2 approved").wait_for()
            click("Review cover letter")
            assert "Fixture Inc" in draft.input_value()
            click("Federal Jobs")
            click("Add job")
            modal.get_by_label("Job title").fill("IT Specialist")
            modal.get_by_label("Company").fill("Test Agency")
            modal.get_by_label("Location", exact=True).fill("Washington, DC")
            modal.get_by_label("Job description").fill(
                "Linux required. GS-11. Series 2210. $95000. Travel required: Occasional travel."
            )
            modal.get_by_text("Qualifications and federal fields").click()
            modal.get_by_label("Specialized experience", exact=True).fill(
                "8.\nTeamwork- Builds trust, cooperation, and pride; helps others.\n"
                "9. Technical Competence- Applies specialized knowledge.\n"
                "One year of specialized experience equivalent to GS-09 is required."
            )
            modal.get_by_role("button", name="Add job").click()
            modal.get_by_text("Generate Application Package").wait_for()
            modal.get_by_text(
                "estimated from the lowest posted grade, GS-11", exact=False
            ).wait_for()
            modal.locator(".inset b").filter(has_text="8. Teamwork").wait_for()
            modal.locator(".missingEvidence summary").click()
            assert (
                modal.locator(".missingEvidence li")
                .filter(has_text="8. Teamwork- Builds trust, cooperation, and pride; helps others.")
                .count()
                == 1
            )
            page.keyboard.press("Escape")
            click("Federal Jobs")
            page.locator(".listing").first.wait_for()
            fits()
            page.get_by_label("GS grade").select_option("GS-11")
            series = page.get_by_label("Occupational series")
            for code in ["2210", "1550", "0335", "0854", "0391"]:
                assert " — " in series.locator(f'option[value="{code}"]').inner_text()
            series.select_option("1550")
            assert page.locator(".listing").count() == 0
            series.select_option("2210")
            page.get_by_label("25% or less (0)").check()
            assert page.locator(".listing").count() == 0
            page.get_by_label("Occasional travel (1)").check()
            assert page.locator(".listing").count() == 1
            click("Clear travel")
            assert page.locator(".travelOptions input:checked").count() == 0
            page.get_by_label("Minimum annual pay").select_option("75000")
            click("Generate shortlist")
            page.get_by_label("Minimum match").fill("0")
            page.get_by_role(
                "button", name=__import__("re").compile("Save .* to shortlist")
            ).click()
            page.get_by_text("jobs added to your federal shortlist", exact=False).wait_for()
            page.locator(".listing").first.wait_for()
            click("Private Jobs")
            click("Reset")
            click("Refresh feeds")
            page.get_by_text("6 new IT postings imported.", exact=False).wait_for()
            toggle = page.get_by_label("US only")
            assert toggle.is_checked() and page.locator(".listing").count() == 6
            assert not page.locator(".listing").filter(has_text="SentinelOne").count()
            toggle.uncheck()
            assert page.locator(".listing").count() == 7
            page.reload()
            click("Private Jobs")
            assert not toggle.is_checked()
            click("Refresh feeds")
            page.get_by_text("0 new IT postings imported.", exact=False).wait_for()
            assert page.locator(".listing").count() == 7
            page.get_by_text(
                "SentinelOne · 1 IT jobs found · 0 new · 1 already imported", exact=False
            ).wait_for()
            assert details == [1]
            toggle.check()
            assert page.locator(".listing").count() == 6
            click("Overview")
            assert not page.locator(".jobRow").filter(has_text="SentinelOne").count()
            click("Application Tracker")
            page.locator(".jobRow").filter(has_text="SentinelOne").first.wait_for()
            click("Recommended Jobs")
            page.get_by_label("Minimum match (%)").fill("67")
            click("Save threshold")
            page.get_by_text("67% minimum match", exact=True).wait_for()
            fits()
            page.locator("header").get_by_role("button", name="Settings").click()
            click("Activity Logs")
            page.get_by_text(
                "SentinelOne · 1 IT jobs found · 0 new · 1 already imported", exact=True
            ).wait_for()
            click("Settings")
            click("Re-evaluate missing fields")
            page.locator(".jobManagement [role=status]").filter(
                has_text="8 jobs checked"
            ).wait_for()
            click("Re-evaluate all jobs")
            page.locator(".jobManagement [role=status]").filter(has_text="all fields").wait_for()
            click("Reset job database")
            page.get_by_text("Remove 6 jobs and keep 2?", exact=True).wait_for()
            click("Confirm reset")
            page.get_by_text("Reset job database · 6 jobs removed · 2 kept", exact=True).wait_for()
            page.reload()
            click("Private Jobs")
            page.locator(".listing").first.wait_for()
            assert page.locator(".listing").count() == 1
            assert not errors
        except Exception:
            print(errors, page.locator("body").inner_text()[-650:])
            raise
        finally:
            b.close()


@pytest.mark.skipif(
    not (bundle / "workspace.json").exists(), reason="Build standalone bundle first"
)
def test_resume_sections_and_review(tmp_path):
    # Use the same two-column content in Word and PDF. The PDF draws its
    # columns in alternating order to catch accidental row-by-row imports.
    doc = Document()
    doc.add_paragraph("Taylor Example")
    table = doc.add_table(4, 2)
    pdf = Canvas(str(tmp_path / "columns.pdf"))
    pdf.drawString(32, 760, "Taylor Example")
    rows = [
        ("Core Skills", "About Me"),
        ("Linux", "I support schools."),
        ("Education", "Work Experience"),
        ("Example College", "Analyst | Example Co"),
    ]
    for i, row in enumerate(rows):
        for j, value in enumerate(row):
            table.cell(i, j).text = value
            pdf.drawString(32 + j * 255, 720 - 20 * i, value)
    doc.save(tmp_path / "columns.docx")
    pdf.save()
    (tmp_path / "columns.txt").write_text(
        "Taylor Example\nCore Skills: Linux\nAcademic Background\nExample College\n"
        "Career Profile: I support schools.\nW O R K   H I S T O R Y\nAnalyst | Example Co\n"
        "References\nAvailable on request."
    )
    with sync_playwright() as p:
        browser = p.chromium.launch(executable_path=shutil.which("chromium"))
        page = browser.new_page()
        page.set_default_timeout(5000)

        def local(route):
            url = urlsplit(route.request.url)
            path = bundle / (url.path.strip("/") or "index.html")
            if url.hostname == "jobforge.test" and path.is_file():
                return route.fulfill(path=path)
            return route.abort()

        page.route("**/*", local)
        page.goto("https://jobforge.test/")
        page.get_by_text("Master Resume", exact=True).first.click()
        for ext in ("docx", "pdf", "txt"):
            page.locator("input[type=file]").set_input_files(tmp_path / ("columns." + ext))
            page.get_by_text("columns." + ext, exact=False).first.wait_for()
            assert page.get_by_label("Professional summary").input_value() == "I support schools."
            assert page.get_by_label("Employment history").input_value() == "Analyst | Example Co"
            assert page.get_by_label("Education").input_value() == "Example College"
            assert page.get_by_label("Technical skills").input_value() == "Linux"
        assert "Available on request." in page.get_by_label("Unassigned resume text").input_value()
        page.get_by_label("Professional summary").fill("Wrong section")
        page.get_by_label("Employment history").fill("My edit")
        page.get_by_text("Re-read original resume", exact=True).click()
        page.get_by_label("Replace Summary").check()
        page.get_by_text("Apply selected sections (1)", exact=True).click()
        assert page.get_by_label("Professional summary").input_value() == "I support schools."
        assert page.get_by_label("Employment history").input_value() == "My edit"
        assert page.get_by_role("button", name="Save verified version").is_disabled()
        browser.close()
