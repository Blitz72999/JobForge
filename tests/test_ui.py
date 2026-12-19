# Drive the desktop web interface against a test server. These scenarios cover the interactions
# between screens, API routes and persisted state.
"""Headless end-to-end workflow using a disposable database and a fixture job."""

import os
import re
import shutil
import socket
import subprocess
import sys
import time
from pathlib import Path

import httpx
import pytest
from playwright.sync_api import expect, sync_playwright


@pytest.fixture
def url(tmp_path):
    assert Path("web/dist/index.html").is_file(), "Build the web app before the full tests."
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        host = "127.0.0.1:" + str(sock.getsockname()[1])
    url = "http://" + host
    proc = subprocess.Popen(
        [
            sys.executable,
            "-m",
            "uvicorn",
            "server.main:app",
            "--port",
            host.split(":")[1],
            "--log-level",
            "warning",
        ],
        env=dict(os.environ, JOBFORGE_DATA=str(tmp_path), JOBFORGE_PREVIEW=host),
    )
    try:
        for _ in range(90):
            try:
                if httpx.get(url).is_success:
                    break
            except httpx.ConnectError:
                time.sleep(0.1)
        yield url
    finally:
        proc.terminate()
        proc.wait(timeout=10)


def test_ui(url):
    with sync_playwright() as p:
        b = (
            p.firefox.launch()
            if os.getenv("JF_FIREFOX")
            else p.chromium.launch(executable_path=shutil.which("chromium"))
        )
        page = b.new_page()
        page.set_default_timeout(5500)
        errors = []
        page.on("pageerror", lambda e: errors.append(e))
        page.goto(url)

        def click(s):
            page.get_by_text(s, exact=True).first.click()

        click("Get started")
        page.locator("input[type=file]").set_input_files(
            dict(
                name="profile.txt",
                mimeType="text/plain",
                buffer="Taylor Test\nSkills: Linux\nExperience\nAdministrator | Example Co\nRemote • May 2022 – Present\n- Supported Linux servers for a small company\nEducation\nBachelor of Science in Computing | Example College\nMay 2022\nConcentration: Networks".encode(),
            )
        )
        page.locator("input[value='Taylor Test']").wait_for()
        expect(page.get_by_label("Employer", exact=True)).to_have_value("Example Co")
        expect(page.get_by_label("Start date").first).to_have_value("2022-05")
        expect(page.get_by_label("Concentration", exact=True)).to_have_value("Networks")
        expect(page.get_by_label("End or graduation date")).to_have_value("2022-05")
        page.get_by_label("Employer", exact=True).fill("Personal edit")
        with page.expect_event("dialog") as dismissed:
            page.once("dialog", lambda dialog: dialog.dismiss())
            click("Rebuild from resume text")
        assert dismissed.value.type == "confirm"
        expect(page.get_by_label("Employer", exact=True)).to_have_value("Personal edit")
        page.once("dialog", lambda dialog: dialog.accept())
        click("Rebuild from resume text")
        expect(page.get_by_label("Employer", exact=True)).to_have_value("Example Co")
        page.get_by_role("checkbox").check()
        click("Save verified version")
        page.get_by_text("New profile version saved").wait_for()
        click("Overview")
        click("Add job")
        modal = page.get_by_role("dialog")
        modal.get_by_label("Job title").fill("Systems Administrator")
        modal.get_by_label("Company").fill("Example")
        modal.get_by_label("Job description").fill("Linux required. Remote.")
        modal.get_by_role("button", name="Add job").click()
        click("Tailor resume")
        original = "- Supported Linux servers for a small company"
        suggestion = "- Provided Linux server support for a small company"

        def with_edits(route):
            response = route.fetch()
            state = response.json()
            for job in state["jobs"]:
                if d := job["drafts"].get("Resume"):
                    d["suggestions"] = [dict(original=original, suggestion=suggestion)]
            route.fulfill(response=response, json=state)

        page.route("**/api/state", with_edits)
        click("Generate")
        editor = page.get_by_label("Draft", exact=True)
        editor.wait_for()
        click("Preview formatted resume")
        page.get_by_role("img", name="Resume page 1").wait_for()
        click("Preview formatted resume")
        expect(page.locator(".buildVersion")).to_have_text(re.compile(r"^v\d+\.\d+\.\d+$"))
        start = editor.input_value()
        assert original in start
        use = page.get_by_role("radio", name="Use suggestion")
        use.check()
        expect(editor).to_have_value(start.replace(original, suggestion))
        page.get_by_role("radio", name="Keep original").check()
        expect(editor).to_have_value(start)
        editor.fill(start.replace(original, "- Edited manually"))
        expect(use).to_be_disabled()
        editor.fill(start)
        use.check()
        click("Save draft")
        page.get_by_text("Draft saved", exact=True).wait_for()
        expect(use).to_be_checked()
        expect(editor).to_have_value(start.replace(original, suggestion))
        # Approve without a separate save. The status, archived text and
        # downloaded copy must agree even after changing a radio choice.
        page.get_by_role("radio", name="Keep original").check()
        click("Save draft")
        expect(page.get_by_text("Original · Saved", exact=True)).to_be_visible()
        use.check()
        expect(page.get_by_text("Suggestion · In draft", exact=False)).to_be_visible()
        click("Approve")
        page.get_by_text("Resume · Approved").wait_for()
        receipt = page.locator(".approvalReceipt")
        expect(receipt).to_contain_text(suggestion)
        expect(receipt).to_contain_text("1 of 1 suggestions included")
        receipt.get_by_text("Show in draft").click()
        assert editor.evaluate("e=>e.value.slice(e.selectionStart,e.selectionEnd)") == suggestion
        with page.expect_download() as approved_download:
            click("TXT")
        saved_text = approved_download.value.path().read_text()
        assert suggestion in saved_text and original not in saved_text
        with page.expect_download() as download:
            click("PDF")
        assert download.value.path().read_bytes().startswith(b"%PDF")
        click("Application review")
        click("Cover letter")
        click("Generate")
        expect(page.get_by_label("Draft", exact=True)).to_have_value(
            __import__("re").compile("Example")
        )
        editor.fill(editor.input_value().replace("Systems Administrator", "Other role"))
        click("Save draft")
        page.get_by_text("Draft saved", exact=True).wait_for()
        click("Application review")
        modal.get_by_text("1 of 2 approved").wait_for()
        modal.get_by_text("Cover letter · Verify job title.", exact=False).wait_for()
        modal.get_by_label("Optimization").select_option("Aggressive")
        page.once("dialog", lambda dialog: dialog.accept())
        click("Generate Application Package")
        modal.get_by_text("0 of 2 approved").wait_for()
        assert modal.locator(".package-text").count() == 2
        expect(modal.get_by_text("Screening questions", exact=True)).to_be_visible()
        modal.get_by_label("Status").select_option("Ready for review")
        click("Save changes")
        page.get_by_text("Application updated").wait_for()
        page.keyboard.press("Escape")
        click("Application Tracker")
        click("Kanban")
        page.get_by_text("Systems Administrator").first.wait_for()
        click("Overview")
        for w in (1440, 1024, 768, 390, 320):
            page.set_viewport_size({"width": w, "height": 844})
            assert page.evaluate("document.documentElement.scrollWidth") <= w
        page.get_by_label("Toggle theme").click()
        assert page.locator(".light").count()
        assert not errors
        b.close()


def test_api_settings_ui(url):
    with sync_playwright() as p:
        b = p.chromium.launch(executable_path=shutil.which("chromium"))
        page = b.new_page()
        page.set_default_timeout(5000)

        def desktop(route):
            result = route.fetch()
            route.fulfill(response=result, json={**result.json(), "preview": False})

        page.route("**/api/state", desktop)
        page.route(
            "**/api/providers/JSearch",
            lambda r: r.fulfill(json=None, body="null", content_type="application/json"),
        )
        page.goto(url)
        page.locator("header").get_by_role("button", name="Settings").click()
        page.locator("aside").get_by_text("Job Source Settings", exact=True).click()
        for _ in range(2):
            page.get_by_text("Add all five USAJOBS IT series", exact=True).click()
        assert (
            page.locator("label")
            .filter(has_text="Sources")
            .locator("textarea")
            .input_value()
            .count("USAJOBS ")
            == 5
        )
        page.get_by_label("Include JSearch in private searches").check()
        page.get_by_label("JSearch API key").fill("fixture-key")
        page.get_by_text("Save JSearch credentials", exact=True).click()
        expect(page.get_by_label("JSearch API key")).to_have_value("")
        expect(page.get_by_label("One Adzuna request per refresh")).to_be_checked()
        expect(page.get_by_label("Prioritize today’s JSearch postings")).to_be_checked()
        page.get_by_label("Credits to reserve for history").fill("2")
        page.get_by_label("JSearch pages per refresh").select_option("20")
        page.get_by_label("Adzuna results per request").fill("100")
        page.get_by_label("Default keywords").fill("Network Engineer")
        page.get_by_text("Save settings", exact=True).last.click()
        page.get_by_text("Settings saved", exact=True).wait_for()
        page.get_by_text("Private Jobs", exact=True).click()
        page.get_by_text("Refresh feeds also queries JSearch", exact=False).wait_for()
        page.locator("header").get_by_role("button", name="Settings").click()
        page.locator("aside").get_by_text("Job Source Settings", exact=True).click()
        expect(page.get_by_label("Default keywords")).to_have_value("Network Engineer")
        expect(page.get_by_label("JSearch pages per refresh")).to_have_value("20")
        expect(page.get_by_label("Adzuna results per request")).to_have_value("100")
        expect(page.get_by_label("Credits to reserve for history")).to_have_value("2")
        page.get_by_label("Prioritize today’s JSearch postings").uncheck()
        page.get_by_label("One request per API per refresh").uncheck()
        expect(page.get_by_label("Adzuna pages per refresh")).to_have_value("5")
        expect(page.get_by_label("Include JSearch in private searches")).to_be_checked()
        expect(page.get_by_label("Also include enabled private APIs")).not_to_be_checked()
        b.close()


def test_local_writer_setup(url):
    with sync_playwright() as p:
        b = p.chromium.launch(executable_path=shutil.which("chromium"))
        page = b.new_page()
        page.set_default_timeout(12000)

        def desktop(route):
            result = route.fetch()
            route.fulfill(response=result, json={**result.json(), "preview": False})

        page.route("**/api/state", desktop)
        page.route("**/api/models", lambda r: r.fulfill(json=["qwen2.5:7b"]))
        page.goto(url)
        page.locator("header").get_by_role("button", name="Settings").click()
        page.locator("aside").get_by_text("AI Model Settings", exact=True).click()
        page.get_by_text("Use qwen2.5:7b", exact=True).click()
        page.get_by_text("Local writing enabled", exact=True).wait_for()
        page.reload()
        page.locator("header").get_by_role("button", name="Settings").click()
        page.locator("aside").get_by_text("AI Model Settings", exact=True).click()
        expect(page.get_by_label("Local model", exact=False)).to_have_value("qwen2.5:7b")
        expect(page.get_by_label("Context (2048–16384)")).to_have_value("4096")
        b.close()


def test_review_screening_batch(url):
    with sync_playwright() as p:
        browser = p.chromium.launch(executable_path=shutil.which("chromium"))
        page = browser.new_page()
        page.set_default_timeout(12000)
        page.goto(url)
        page.get_by_text("Get started", exact=True).click()
        page.get_by_label("Full name", exact=False).first.fill("Fictional User")
        page.get_by_label("Salary expectations").fill("$80,000")
        page.get_by_label("Availability", exact=True).fill("April")
        page.get_by_text("Firefox autofill records", exact=False).click()
        page.get_by_text("Add employment", exact=True).click()
        page.get_by_label("Employer", exact=True).fill("Test Org")
        page.get_by_label("Job title", exact=True).fill("Analyst")
        page.get_by_role("checkbox").check()
        page.get_by_text("Save verified version").click()
        page.get_by_text("New profile version saved").wait_for()
        page.get_by_text("Answer Library", exact=True).first.click()
        page.get_by_label("Question", exact=True).fill("Salary expectations?")
        page.get_by_text("Add question", exact=True).click()
        page.get_by_label("Question", exact=True).last.fill("When can you start?")
        page.get_by_text("Draft unanswered questions", exact=True).click()
        expect(page.get_by_role("textbox", name="Answer", exact=True).last).to_have_value("April")
        page.get_by_label("Maximum characters").last.fill("3")
        expect(page.get_by_role("checkbox").last).to_be_disabled()
        page.get_by_label("Maximum characters").last.fill("10")
        for box in page.get_by_role("checkbox").all():
            box.check()
        page.get_by_text("Approve & save (2)", exact=True).click()
        page.get_by_text("Reviewed answers saved").wait_for()
        expect(page.get_by_text("Reuse", exact=True)).to_have_count(2)
        browser.close()


# Generate enough history to cross a page boundary and verify older entries remain accessible.
def test_activity_pages(url):
    with sync_playwright() as p:
        b = p.chromium.launch(executable_path=shutil.which("chromium"))
        page = b.new_page()
        page.set_default_timeout(6500)
        page.goto(url)
        page.evaluate("""async()=>{for(let i=0;i<51;i++){
          const r=await fetch('/api/settings',{method:'POST',headers:{'X-JobForge':'1','Content-Type':'application/json'},body:'{}'});
          if(!r.ok)throw Error('setup failed')
        }}""")
        page.locator("header").get_by_role("button", name="Settings").click()
        page.locator("aside").get_by_text("Activity Logs", exact=True).click()
        nav = page.get_by_role("navigation", name="Activity pages above")
        page.get_by_text("1–25 of 51 entries").wait_for()
        nav.get_by_text("Next").click()
        page.get_by_text("26–50 of 51 entries").wait_for()
        nav.get_by_text("Last").click()
        page.get_by_text("51–51 of 51 entries").wait_for()
        expect(nav.get_by_text("Next")).to_be_disabled()
        nav.get_by_text("Previous").click()
        page.get_by_text("26–50 of 51 entries").wait_for()
        nav.get_by_text("First").click()
        page.get_by_text("1–25 of 51 entries").wait_for()
        b.close()


def test_state_age_and_suggestions(url):
    from datetime import date, timedelta

    with sync_playwright() as p:
        b = p.chromium.launch(executable_path=shutil.which("chromium"))
        page = b.new_page(
            geolocation={"latitude": 42.36, "longitude": -71.06}, permissions=["geolocation"]
        )
        page.set_default_timeout(5000)
        page.goto(url)
        page.get_by_text("Use my location", exact=True).click()
        expect(page.get_by_label("Home state")).to_have_value("MA")
        page.get_by_text("Save state", exact=True).click()
        expect(page.get_by_text("Massachusetts first", exact=True)).to_be_visible()
        for i, age in enumerate([8, 7, None]):
            job = dict(
                title="Network Engineer",
                sector="Private",
                company=f"Agency {i}",
                location="Boston, MA" if not i else "Dallas, TX",
                posted=str(date.today() - timedelta(days=age)) if age else "",
                description="4 years of experience. Fixed-term appointment. No relocation assistance. Hybrid work schedule. Up to 25% domestic travel."
                if not i
                else "Long-term planning.",
            )
            assert (
                page.evaluate(
                    """async j=>(await fetch('/api/jobs',{method:'POST',headers:{'X-JobForge':'1','Content-Type':'application/json'},body:JSON.stringify(j)})).status""",
                    job,
                )
                == 200
            )
        page.reload()
        expect(page.get_by_text("Massachusetts first", exact=True)).to_be_visible()
        page.get_by_text("Private Jobs", exact=True).first.click()
        expect(page.locator(".listingMain")).to_have_count(3)
        expect(page.locator(".listing .postingAge")).to_have_count(1)
        expect(page.locator(".listingMain").first).to_contain_text("Boston")
        for i, values in enumerate(
            [
                ["Mid-level", "Term", "Not authorized", "Eligible", "25%"],
                ["N/A"] * 4 + ["Not required"],
            ]
        ):
            page.locator(".listingMain").nth(i).click()
            form = (
                page.locator("details")
                .filter(has=page.get_by_text("Review extracted fields", exact=True))
                .last
            )
            form.locator("summary").first.click()
            expect(form.get_by_label("IT specialty")).to_have_value(
                "Network Engineering & Administration"
            )
            for label, value in zip(
                ["Experience level", "Appointment", "Relocation", "Telework", "Travel (e.g. 25%)"],
                values,
            ):
                expect(
                    form.get_by_role(
                        "textbox" if label.startswith("Travel") else "combobox",
                        name=label,
                        exact=True,
                    )
                ).to_have_value(value)
            if i == 0:
                page.get_by_role("button", name="Close", exact=True).click()
        b.close()


def test_expanded_budget_settings(url):
    with sync_playwright() as p:
        b = p.chromium.launch(executable_path=shutil.which("chromium"))
        page = b.new_page()
        page.set_default_timeout(5000)

        def desktop(route):
            result = route.fetch()
            route.fulfill(response=result, json={**result.json(), "preview": False})

        page.route("**/api/state", desktop)
        page.goto(url)
        page.locator("header").get_by_role("button", name="Settings").click()
        page.locator("aside").get_by_text("Job Source Settings", exact=True).click()
        page.get_by_label("Include JSearch in private searches").check()
        expect(page.get_by_label("Expanded JSearch")).not_to_be_checked()
        page.get_by_role("button", name="Pro 300 daily").click()
        expect(page.get_by_label("Expanded JSearch")).to_be_checked()
        pages = page.get_by_role("combobox", name="JSearch pages per request", exact=True)
        expect(pages).to_have_value("20")
        pages.select_option("5")
        assert "cybersecurity" in page.get_by_label("Additional IT searches").input_value()
        expect(page.get_by_label("JSearch pages per refresh")).to_have_count(0)
        page.get_by_text("Save settings", exact=True).last.click()
        page.get_by_text("Settings saved", exact=True).wait_for()
        page.get_by_text("Overview", exact=True).first.click()
        assert (
            page.evaluate(
                """async()=> (await (await fetch('/api/state',{headers:{'X-JobForge':'1'}})).json()).settings.JSearchBatchPages"""
            )
            == 5
        )
        panel = page.locator(".creditPanel")
        for value in ["300", "10,000", "9,300"]:
            expect(panel.get_by_text(value, exact=True)).to_be_visible()
        for width in [1280, 390, 320]:
            page.set_viewport_size({"width": width, "height": 860})
            assert page.evaluate("document.documentElement.scrollWidth") <= width
        b.close()


def test_free_and_custom_jsearch_budgets(url):
    with sync_playwright() as p:
        b = p.chromium.launch(executable_path=shutil.which("chromium"))
        page = b.new_page()
        page.set_default_timeout(5500)

        def desktop(route):
            result = route.fetch()
            route.fulfill(response=result, json={**result.json(), "preview": False})

        page.route("**/api/state", desktop)
        page.goto(url)
        page.locator("header").get_by_role("button", name="Settings").click()
        page.locator("aside").get_by_text("Job Source Settings", exact=True).click()
        daily = page.get_by_label("JSearch daily limit", exact=True)
        period = page.get_by_label("JSearch 31-day limit", exact=True)
        custom = page.get_by_role("button", name="Custom Enter your limits")
        free = page.get_by_role("button", name="Free 6 daily")
        save = page.get_by_text("Save settings", exact=True).last
        expect(custom).to_have_attribute("aria-pressed", "true")
        expect(daily).to_have_value("5")
        expect(period).to_have_value("180")
        for invalid in ["", "-1", "0.5"]:
            daily.fill(invalid)
            expect(save).to_be_disabled()
        daily.fill("6400")
        period.fill("200000")
        expect(save).to_be_enabled()
        free.click()
        expect(free).to_have_attribute("aria-pressed", "true")
        expect(daily).to_have_count(0)
        expect(page.get_by_label("Expanded JSearch")).not_to_be_checked()
        save.click()
        page.get_by_text("Settings saved", exact=True).wait_for()

        def settings():
            return page.evaluate(
                """async ()=>(await (await fetch('/api/state',{headers:{'X-JobForge':'1'}})).json()).settings"""
            )

        s = settings()
        assert (s["JSearchDaily"], s["JSearchPeriod"]) == (6, 200)
        assert not s["JSearch"] and not s["scheduleApis"]
        assert (s["AdzunaDaily"], s["AdzunaPeriod"]) == (5, 180)
        page.reload()
        page.locator("header").get_by_role("button", name="Settings").click()
        page.locator("aside").get_by_text("Job Source Settings", exact=True).click()
        expect(free).to_have_attribute("aria-pressed", "true")
        custom.click()
        expect(daily).to_have_value("6400")
        expect(period).to_have_value("200000")
        save.click()
        page.get_by_text("Settings saved", exact=True).wait_for()
        s = settings()
        assert (s["JSearchDaily"], s["JSearchPeriod"]) == (6400, 200000)
        b.close()


# Follow the selected job between screens and check which saved document is affected by history
# actions.
def test_job_picker_and_document_history(url):
    with sync_playwright() as p:
        b = p.chromium.launch(executable_path=shutil.which("chromium"))
        page = b.new_page()
        page.set_default_timeout(5000)
        page.goto(url)
        errors = []
        page.on("pageerror", lambda error: errors.append(str(error)))
        page.evaluate("""async ()=>{
            const post=async (name,data)=>{
                const result=await fetch('/api/'+name,{method:'POST',headers:{'X-JobForge':'1','Content-Type':'application/json'},body:JSON.stringify(data)});
                if(!result.ok)throw Error(await result.text());
                return result.json()
            };
            await post('profile',{name:'Test Person',verified:true,skills:'Linux'});
            for(let i=0;i<23;i++){
                const id=await post('jobs',{company:'Employer '+i,title:'IT Specialist',description:'Linux required.',location:i===0?'Albany, NY':'Boston, MA',requisition:'REF-'+i,sector:i===0?'Federal':'Private'});
                if(i===0)await post('jobs/'+id,{saved:true});
                if(i===1)await post('jobs/'+id+'/generate',{});
            }
        }""")
        page.reload()

        def click(name):
            page.get_by_text(name, exact=True).first.click()

        click("Resume Studio")
        rows = page.locator(".pickerRow")
        expect(rows).to_have_count(10)
        expect(rows.first).to_contain_text("Employer 0")
        expect(rows.nth(1)).to_contain_text("Employer 1 ·")
        click("All jobs")
        click("Next")
        click("Next")
        expect(rows).to_have_count(3)
        click("Saved jobs")
        expect(rows).to_have_count(1)
        click("In progress")
        expect(rows).to_have_count(1)
        click("All jobs")
        page.get_by_label("Job sector").select_option("Federal")
        expect(rows).to_have_count(1)
        page.get_by_role("searchbox", name="Search by job").fill("Albany REF-0")
        rows.first.click()
        expect(page.locator(".selectedPosting")).to_contain_text("Employer 0")
        expect(page.get_by_label("Resume template")).to_have_value("Federal resume")
        click("Change job")
        click("Recently viewed")
        expect(rows.first).to_contain_text("Employer 0")
        click("Cover Letter Studio")
        expect(page.locator(".selectedPosting")).to_have_count(0)
        click("Private Jobs")
        listing = page.locator(".listing").filter(has_text="Employer 1 ·")
        listing.locator(".jobActions").click()
        modal = page.get_by_role("dialog")
        modal.get_by_text("Tailor resume", exact=True).click()
        expect(page.locator(".selectedPosting")).to_contain_text("Employer 1 ·")
        editor = page.get_by_label("Draft", exact=True)
        old = editor.input_value()
        editor.fill("Reviewed text for this position.")
        click("Save draft")
        page.get_by_text("Draft saved", exact=True).wait_for()
        click("Private Jobs")
        listing.locator(".jobActions").click()
        modal.get_by_text("Generate package", exact=True).click()
        modal.get_by_text("0 of 2 approved").wait_for()
        page.keyboard.press("Escape")
        click("Document History")
        expect(rows).to_have_count(3)
        page.get_by_label("Generated on").fill("2000-01-01")
        expect(rows).to_have_count(0)
        page.get_by_label("Generated on").fill("")
        page.get_by_role("searchbox", name="Search by job").fill("Employer REF-1")
        page.get_by_label("Document type").select_option("Resume")
        expect(rows).to_have_count(2)
        click("View version")
        expect(page.locator(".documentLog pre")).to_have_text(old)
        click("Close preview")
        click("Open draft")
        expect(editor).to_have_value("Reviewed text for this position.")
        click("Document History")
        archive = page.get_by_role("button", name=re.compile("Remove version of Resume"))
        archive.click()
        click("Cancel")
        expect(rows).to_have_count(3)
        archive.click()
        click("Remove version")
        expect(rows).to_have_count(2)
        page.get_by_role("button", name=re.compile("Remove draft of Resume")).click()
        click("Remove draft")
        expect(rows).to_have_count(1)
        page.reload()
        click("Document History")
        expect(rows).to_have_count(1)
        expect(rows.first).to_contain_text("Cover letter")
        click("Answer Library")
        click("Select a job")
        page.get_by_role("searchbox", name="Search by job").fill("REF-0")
        rows.first.click()
        expect(page.locator(".selectedPosting")).to_contain_text("Albany")
        click("Change job")
        click("Use a general answer")
        expect(page.locator(".selectedPosting")).to_contain_text("General answer")
        assert not errors
        b.close()


def test_adzuna_plans_and_dashboard(url):
    with sync_playwright() as p:
        b = p.chromium.launch(executable_path=shutil.which("chromium"))
        page = b.new_page()
        page.set_default_timeout(6000)

        def desktop(route):
            result = route.fetch()
            route.fulfill(response=result, json={**result.json(), "preview": False})

        page.route("**/api/state", desktop)
        page.goto(url)
        sources = page.locator("aside").get_by_text("Job Source Settings", exact=True)
        page.locator("header").get_by_role("button", name="Settings").click()
        sources.click()
        group = page.get_by_role("group", name="Adzuna request limits")
        paid = group.get_by_role("button", name="API Access")
        pro = group.get_by_role("button", name="Pro ·")
        free = group.get_by_role("button", name="Free")
        custom = group.get_by_role("button", name="Custom")
        save = page.get_by_text("Save settings", exact=True).last
        daily = page.get_by_label("Adzuna daily budget")
        expect(custom).to_have_attribute("aria-pressed", "true")
        daily.fill("12")
        pro.click()
        expect(daily).to_have_value("0")
        daily.fill("-1")
        expect(save).to_be_disabled()
        daily.fill("350")
        page.get_by_label("Adzuna 31-day limit").fill("12000")
        page.get_by_label("Adzuna 7-day limit").fill("3000")
        page.get_by_label("Adzuna per-minute limit").fill("80")
        free.click()
        expect(page.get_by_label("Expanded Adzuna")).not_to_be_checked()
        expect(daily).to_have_count(0)
        paid.click()
        expect(page.get_by_label("Expanded Adzuna")).to_be_checked()
        expect(page.get_by_label("Expanded JSearch")).not_to_be_checked()
        expect(page.get_by_label("Include Adzuna in private searches")).not_to_be_checked()
        expect(page.get_by_label("Adzuna IT searches")).to_have_value(re.compile("cybersecurity"))
        page.get_by_label("Include Adzuna in private searches").check()
        save.click()
        page.get_by_text("Settings saved", exact=True).wait_for()
        page.reload()
        panel = page.get_by_role("region", name="Adzuna requests")
        for amount in ["160", "5,000", "4,960"]:
            expect(panel.get_by_text(amount, exact=True)).to_be_visible()
        page.get_by_text("Private Jobs", exact=True).first.click()
        expect(panel).to_be_visible()
        expect(page.get_by_text("Expanded Adzuna can use", exact=False)).to_be_visible()
        page.locator("header").get_by_role("button", name="Settings").click()
        sources.click()
        expect(paid).to_have_attribute("aria-pressed", "true")
        pro.click()
        expect(daily).to_have_value("350")
        expect(page.get_by_label("Adzuna per-minute limit")).to_have_value("80")
        custom.click()
        expect(daily).to_have_value("12")
        page.get_by_label("Expanded Adzuna").uncheck()
        page.get_by_label("Prioritize Adzuna postings").check()
        page.get_by_label("Adzuna pages per refresh").select_option("20")
        page.get_by_label("Adzuna requests to reserve").fill("4")
        for width in [1280, 390, 320]:
            page.set_viewport_size({"width": width, "height": 860})
            assert page.evaluate("document.documentElement.scrollWidth") <= width
        b.close()


def test_desktop_controls(url):
    with sync_playwright() as p:
        b = p.chromium.launch(executable_path=shutil.which("chromium"))
        page = b.new_page()
        page.set_default_timeout(5000)
        page.goto(url)
        page.get_by_text("Overview", exact=True).first.wait_for()
        power = page.get_by_role("button", name="Stop JobForge", exact=True)
        expect(power).to_have_count(0)
        actions = []

        def state(route):
            data = route.fetch().json()
            route.fulfill(json={**data, "preview": False, "desktop": {"startup": not actions}})

        def handle(route):
            actions.append(route.request.post_data_json)
            route.fulfill(
                json={"stopping": True} if route.request.url.endswith("stop") else actions[-1]
            )

        page.route("**/api/state", state)
        page.route("**/api/desktop/*", handle)
        page.reload()
        page.locator(".local").click()
        start = page.get_by_label("Start JobForge with Windows")
        expect(start).to_be_checked()
        start.uncheck()
        page.get_by_text("Automatic startup disabled", exact=True).wait_for()
        expect(start).not_to_be_checked()
        power.click()
        modal = page.get_by_role("dialog")
        modal.get_by_text("Cancel", exact=True).click()
        assert actions == [{"enabled": False}]
        for width in (1440, 1024, 390, 320):
            page.set_viewport_size({"width": width, "height": 850})
            expect(power).to_be_visible()
            assert page.evaluate("document.documentElement.scrollWidth") <= width
        power.click()
        modal.get_by_role("button", name="Stop JobForge", exact=True).click()
        page.get_by_text("Shutdown requested", exact=True).wait_for()
        assert actions == [{"enabled": False}, {}]
        b.close()


def test_windows_notification_settings(url):
    with sync_playwright() as p:
        b = p.chromium.launch(executable_path=shutil.which("chromium"))
        page = b.new_page()
        page.set_default_timeout(5500)

        def settings():
            page.goto(url)
            page.locator(".local").click()
            page.get_by_text("Workflow", exact=True).wait_for()

        def desktop(route):
            response = route.fetch()
            route.fulfill(
                response=response,
                json={**response.json(), "preview": False, "desktop": {"startup": True}},
            )

        settings()
        alerts = page.get_by_role("region", name="Windows notifications")
        expect(alerts).to_have_count(0)
        page.route("**/api/state", desktop)
        settings()
        all_alerts = alerts.get_by_label("Notify me about new jobs")
        private = alerts.get_by_label("Private jobs")
        federal = alerts.get_by_label("Federal jobs")
        for toggle in (all_alerts, private, federal):
            expect(toggle).to_be_checked()
        federal.uncheck()
        all_alerts.uncheck()
        expect(federal).to_be_disabled()
        expect(private).to_be_disabled()
        page.get_by_text("Save settings", exact=True).click()
        page.get_by_text("Settings saved", exact=True).wait_for()
        settings()
        expect(all_alerts).not_to_be_checked()
        all_alerts.check()
        expect(private).to_be_checked()
        expect(federal).not_to_be_checked()
        private.uncheck()
        federal.check()
        page.get_by_text("Save settings", exact=True).click()
        page.get_by_text("Settings saved", exact=True).wait_for()
        settings()
        expect(private).not_to_be_checked()
        expect(federal).to_be_checked()
        for width in (1280, 390, 320):
            page.set_viewport_size({"width": width, "height": 850})
            assert page.evaluate("document.documentElement.scrollWidth") <= width
        b.close()


def test_job_management_and_posting_age(url):
    with sync_playwright() as p:
        b = p.chromium.launch(executable_path=shutil.which("chromium"))
        page = b.new_page()
        page.set_default_timeout(5500)
        page.goto(url)
        page.evaluate("""async ()=>{
          for (const sector of ["Federal","Private"]) {
            for(const age of [7,8,null,"invalid"]) {
              const d=new Date();
              d.setDate(d.getDate()-age);
              const posted=age==="invalid"?"2025-02-31":age?d.toLocaleDateString("sv-SE"):"";
              const response=await fetch("/api/jobs",{method:"POST",
                headers:{"X-JobForge":"1","Content-Type":"application/json"},
                body:JSON.stringify({company:sector+age,title:"Senior Network Engineer",sector,posted,
                description:"This is a fixed-term position. Relocation assistance is offered. Work from home. Up to 15% domestic travel.",location:"Boston, MA"})});
              if(!response.ok)throw Error(await response.text());
            }
          }
        }""")
        page.reload()
        listing = page.locator(".listing")
        toggle = page.get_by_label("Hide jobs over 1 week old")
        for sector in ("Private", "Federal"):
            page.get_by_text(sector + " Jobs", exact=True).first.click()
            expect(listing).to_have_count(4)
            expect(listing.locator(".postingAge")).to_have_count(1)
            toggle.check()
            expect(listing).to_have_count(3)
            expect(listing.locator(".postingAge")).to_have_count(0)
        page.get_by_text("Private Jobs", exact=True).first.click()
        expect(toggle).to_be_checked()
        page.get_by_text("Reset", exact=True).first.click()
        expect(listing).to_have_count(4)
        page.locator(".local").click()
        panel = page.locator(".jobManagement")
        panel.get_by_text("Re-evaluate missing fields", exact=True).click()
        expect(panel.get_by_role("status")).to_contain_text("8 updated")
        data = page.evaluate("""async()=> (await (await fetch('/api/state',
          {headers:{'X-JobForge':'1'}})).json()).jobs""")
        for j in data:
            assert (
                j["category"] == "Network Engineering & Administration" and j["level"] == "Senior"
            )
            assert j["travel"] == "15%" and j["appointment"].title() == "Term"
            assert j["telework"] == "Eligible" and j["relocation"] == "Authorized"
        panel.get_by_text("Re-evaluate all jobs", exact=True).click()
        expect(panel.get_by_role("status")).to_contain_text("0 updated")
        panel.get_by_text("Reset job database").click()
        expect(panel).to_contain_text("Remove 0 jobs and keep 8?")
        panel.get_by_text("Cancel").click()
        expect(panel.get_by_text("Confirm reset")).to_have_count(0)
        page.set_viewport_size({"width": 390, "height": 840})
        assert page.evaluate("document.documentElement.scrollWidth") <= 390
        b.close()


# Check the rendered evidence list for fragments that would make a qualification hard to
# interpret.
def test_federal_experience_and_missing_evidence(url):
    with sync_playwright() as p:
        b = p.chromium.launch(executable_path=shutil.which("chromium"))
        page = b.new_page()
        page.set_default_timeout(5000)
        page.goto(url)
        page.evaluate("""async ()=>{
          const post=async (kind,data)=>{
            const r=await fetch("/api/"+kind,{method:"POST",headers:{"Content-Type":"application/json","X-JobForge":"1"},body:JSON.stringify(data)});
            if(!r.ok) throw Error(await r.text());
          };
          await post("profile",{name:"Test", verified:true, experience:"Bookkeeping"});
          const text="One year of specialized experience equivalent to GS-12 is required.";
          const base={title:"IT Specialist",location:"Boston, MA",sector:"Federal",description:text};
          await post("jobs",{...base,company:"Agency",grade:"GS-13",
            specialized:text+"\\n8.\\nTeamwork- Build trust, cooperate, and collaborate; help others.\\n9. Technical Competence- Apply knowledge."});
          await post("jobs",{...base,company:"Multiple grades",grade:"GS-09–GS-11"});
          await post("jobs",{...base,company:"Excepted service",grade:"GG-11",schedule:"Job sharing",appointment:"Permanent"});
          await post("jobs",{...base,company:"Acquisition",grade:"NH-02"});
          await post("jobs",{...base,company:"Lower grade reference only"});
          await post("jobs",{...base,company:"Manual",grade:"GS-13",level:"Expert"});
          await post("jobs",{...base,company:"Private",sector:"Private",description:"Required experience with routers, switches, or firewalls; familiarity with audits."});
        }""")
        page.reload()
        page.locator(".local").click()
        panel = page.locator(".jobManagement")
        panel.get_by_text("Re-evaluate all jobs", exact=True).click()
        expect(panel.get_by_role("status")).to_contain_text("7 jobs checked")
        page.get_by_text("Federal Jobs", exact=True).first.click()
        level = page.get_by_role("combobox", name="Experience", exact=True)
        listing = page.locator(".listingMain")
        for value, company in [
            ("Mid-level", "Excepted service"),
            ("Entry level / new grad", "Acquisition"),
            ("Junior", "Multiple grades"),
            ("Expert", "Manual"),
            ("N/A", "Lower grade reference only"),
            ("Senior", "Agency"),
        ]:
            level.select_option(value)
            expect(listing).to_have_count(1)
            expect(listing).to_contain_text(company)
        expect(listing).to_contain_text("Senior (estimated)")
        listing.click()
        dialog = page.get_by_role("dialog")
        expect(
            dialog.get_by_text("estimated from the lowest posted grade", exact=False)
        ).to_be_visible()
        expect(dialog.locator("section .inset b").filter(has_text="8. Teamwork")).to_have_count(1)
        dialog.locator(".missingEvidence summary").click()
        expect(dialog.locator(".missingEvidence li")).to_have_count(3)
        expect(dialog.locator(".missingEvidence h3")).to_have_count(1)
        page.keyboard.press("Escape")
        page.get_by_text("Private Jobs", exact=True).first.click()
        listing.click()
        dialog.locator(".missingEvidence summary").click()
        expect(
            dialog.locator(".missingEvidence h3").filter(has_text="Required").locator("../ul/li")
        ).to_have_text(
            "Required experience with routers, switches, or firewalls; familiarity with audits."
        )
        b.close()


def test_recommendations_and_adzuna_description(url):
    with sync_playwright() as p:
        b = p.chromium.launch(executable_path=shutil.which("chromium"))
        page = b.new_page()
        page.set_default_timeout(5500)
        page.goto(url)
        page.get_by_text("Recommended Jobs", exact=True).first.click()
        expect(page.get_by_text("75% minimum match")).to_be_visible()
        expect(page.get_by_text("Set up your master resume")).to_be_visible()
        page.evaluate("""async ()=>{
          const post=async (path,data)=>{
            const r=await fetch("/api/"+path,{method:"POST",headers:{"Content-Type":"application/json","X-JobForge":"1"},body:JSON.stringify(data)});
            if(!r.ok) throw Error(await r.text());
            return r.json();
          };
          await post("profile",{name:"Test",verified:true,skills:"Linux, Azure, DNS"});
          await post("settings",{threshold:80,base:"Boston, MA"});
          const common={title:"Network Engineer",location:"Boston, MA",sector:"Private",skills:"Linux"};
          for(const [company,status] of [["Old","Applied"],["Closed","Archived"],["Declined","Rejected"],["Dropped","Withdrawn"]]) {
            const id=await post("jobs",{...common,company});
            await post("jobs/"+id,{status});
          }
          await post("jobs",{...common,company:"Agency",sector:"Federal"});
          await post("jobs",{...common,company:"Low match",skills:"Kubernetes"});
          await post("jobs",{...common,company:"Adzuna Corp",skills:"",title:"Network Engineer - Linux",source:"Adzuna",appointment:"Contract",schedule:"Full-time",employment:"Full-time",description:"Join our team.",url:"https://example.org/job"});
        }""")
        page.reload()
        page.get_by_text("Recommended Jobs", exact=True).first.click()
        expect(page.get_by_text("80% minimum match")).to_be_visible()
        rows = page.locator(".jobRow")
        expect(rows).to_have_count(1)
        expect(rows.filter(has_text="Agency")).to_have_count(1)
        expect(rows.filter(has_text="Adzuna Corp")).to_have_count(0)
        page.get_by_text("Private Jobs", exact=True).first.click()
        page.locator(".listingMain").filter(has_text="Adzuna Corp").click()
        modal = page.get_by_role("dialog")
        expect(modal.get_by_text("Adzuna limits search", exact=False)).to_be_visible()
        modal.get_by_text("Add full description", exact=True).click()
        full = "Hybrid role. 5 years of experience. Requirements:\nDNS and Azure required. Travel up to 20%. No relocation assistance."
        modal.get_by_label("Full job description", exact=True).fill(full)
        modal.get_by_text("Save and re-extract fields", exact=True).click()
        expect(modal.get_by_text("Full description added", exact=True)).to_be_visible()
        modal.get_by_text("Review extracted fields", exact=True).click()
        expect(modal.get_by_role("combobox", name="IT specialty", exact=True)).to_have_value(
            "Network Engineering & Administration"
        )
        expect(modal.get_by_label("Technical skills", exact=True)).to_have_value(
            re.compile("Azure")
        )
        expect(modal.get_by_label("Travel (e.g. 25%)", exact=True)).to_have_value("20%")
        for label, value in [
            ("Experience level", "Mid-level"),
            ("Telework", "Eligible"),
            ("Schedule", "Full-time"),
            ("Appointment", "Contract"),
            ("Relocation", "Not authorized"),
        ]:
            expect(modal.get_by_role("combobox", name=label, exact=True)).to_have_value(value)
        page.keyboard.press("Escape")
        page.get_by_text("Private Jobs", exact=True).first.click()
        page.get_by_role("combobox", name="Job type", exact=True).select_option("Contract")
        expect(page.locator(".listingMain")).to_have_count(1)
        page.locator(".listingMain").first.click()
        expect(modal.get_by_text("Full description added", exact=True)).to_be_visible()
        page.keyboard.press("Escape")
        page.get_by_text("Recommended Jobs", exact=True).first.click()
        minimum = page.get_by_label("Minimum match (%)")
        save = page.get_by_role("button", name="Save threshold")
        for invalid in ["", "-1", "2.5", "101"]:
            minimum.fill(invalid)
            expect(save).to_be_disabled()
        minimum.fill("0")
        save.click()
        expect(page.get_by_text("0% minimum match", exact=True)).to_be_visible()
        expect(rows.filter(has_text="Adzuna Corp")).to_have_count(1)
        expect(rows.filter(has_text="Low match")).to_have_count(1)
        page.reload()
        page.get_by_text("Recommended Jobs", exact=True).first.click()
        expect(minimum).to_have_value("0")
        sidebar = page.locator("aside")
        expect(sidebar.get_by_text("System", exact=True)).to_have_count(0)
        gear = page.locator("header").get_by_role("button", name="Settings")
        gear.click()
        expect(sidebar.get_by_text("System", exact=True)).to_be_visible()
        sidebar.get_by_text("Job Source Settings", exact=True).click()
        expect(minimum).to_have_count(0)
        expect(sidebar.get_by_text("Activity Logs", exact=True)).to_be_visible()
        sidebar.get_by_text("Overview", exact=True).click()
        expect(sidebar.get_by_text("System", exact=True)).to_have_count(0)
        b.close()


def test_local_adzuna_enrichment_ui(url, tmp_path):
    from sqlalchemy import create_engine
    from sqlalchemy.orm import Session

    from server.jobs import Job, ingest

    engine = create_engine("sqlite:///" + str(tmp_path / "jobforge.db"))
    excerpt = (
        "Support customers across three sites and maintain our regional network infrastructure."
    )
    with Session(engine) as db, db.begin():
        for name in ("Network Engineer", "Systems Administrator"):
            for source in ("Adzuna", "Greenhouse"):
                full = source == "Greenhouse"
                text = excerpt if name == "Network Engineer" or full else "Join our company."
                if full:
                    text += "\nQualifications:\n5 years of experience\nLinux and DNS\nPreferred skills:\nKubernetes\nBenefits:\nHealth insurance and paid leave. Travel up to 15%."
                job = Job(
                    source=source,
                    company="Fixture Inc." if full else "Fixture",
                    title=name,
                    location="Boston, MA",
                    sector="Private",
                    description=text,
                )
                ingest(db, job, [])
    engine.dispose()
    with sync_playwright() as p:
        b = p.chromium.launch(executable_path=shutil.which("chromium"))
        page = b.new_page()
        page.set_default_timeout(5500)
        page.goto(url)
        private = page.get_by_text("Private Jobs", exact=True).first
        private.click()
        expect(page.locator(".listingMain .descriptionStatus.partial")).to_have_count(2)
        page.locator(".local").click()
        panel = page.locator(".jobManagement")
        panel.get_by_text("Enrich Adzuna jobs", exact=True).click()
        expect(panel.get_by_role("status")).to_contain_text("1 enriched · 1 needs review")
        private.click()
        page.locator(".listingMain").get_by_text("Needs review", exact=True).click()
        modal = page.get_by_role("dialog")
        expect(modal.get_by_text("could not confirm", exact=False)).to_be_visible()
        page.keyboard.press("Escape")
        page.locator(".listingMain").get_by_text("Full description", exact=True).click()
        expect(modal.get_by_text("Matched with Greenhouse", exact=True)).to_be_visible()
        modal.get_by_text("Original Adzuna excerpt", exact=True).click()
        expect(modal.locator(".adzunaDetails").get_by_text(excerpt, exact=True)).to_be_visible()
        modal.get_by_text("Review extracted fields", exact=True).click()
        expect(modal.get_by_label("Technical skills", exact=True)).to_have_value(re.compile("DNS"))
        expect(modal.get_by_role("combobox", name="Experience level", exact=True)).to_have_value(
            "Mid-level"
        )
        b.close()


def test_match_insights_and_expired_listings(url):
    from datetime import date, timedelta

    with sync_playwright() as p:
        b = p.chromium.launch(executable_path=shutil.which("chromium"))
        page = b.new_page()
        page.set_default_timeout(5500)
        page.goto(url)
        dates = [(date.today() - timedelta(days=n)).isoformat() for n in (31, 61)]
        page.evaluate(
            """async dates=>{
          const post=async (path,data)=>{
            const r=await fetch("/api/"+path,{method:"POST",headers:{"Content-Type":"application/json","X-JobForge":"1"},body:JSON.stringify(data)});
            if(!r.ok) throw Error(await r.text());
          };
          await post("profile",{name:"Test",verified:true,skills:"Linux"});
          await post("settings",{threshold:75,base:"Boston, MA"});
          const common={title:"Network Engineer",location:"Boston, MA",sector:"Private",skills:"Kubernetes",eligibility:"Must be eligible to work in the US."};
          await post("jobs",{...common,company:"Possible",posted:dates[0]});
          await post("jobs",{...common,company:"Expired Example",posted:dates[1]});
        }""",
            dates,
        )
        page.reload()
        page.get_by_text("Private Jobs", exact=True).first.click()
        rows = page.locator(".listing")
        expect(rows).to_have_count(1)
        expect(rows).to_contain_text("Possibly expired")
        page.get_by_role("combobox", name="Availability", exact=True).select_option("expired")
        expect(rows).to_have_count(1)
        expect(rows).to_contain_text("Expired Example")
        page.get_by_role("combobox", name="Availability", exact=True).select_option("default")
        page.get_by_text("Recommended Jobs", exact=True).first.click()
        pane = page.locator(".matchInsights")
        pane.locator("summary").click()
        expect(pane).to_contain_text("1 of 1")
        expect(pane).to_contain_text("Checks carry no point deduction")
        expect(pane).to_contain_text("eligibility")
        pane.get_by_label("Analyze job sector").select_option("Federal")
        expect(pane).to_contain_text("0 of 0")
        pane.get_by_label("Analyze job sector").select_option("Private")
        pane.get_by_text("Kubernetes", exact=True).click()
        expect(page.get_by_role("dialog")).to_contain_text("Possible")
        page.reload()
        page.locator(".settingsGear").first.click()
        controls = page.locator(".expirationSettings")
        controls.get_by_label("Automatically remove expired").uncheck()
        controls.get_by_role("button", name="Save expiration settings").click()
        controls.get_by_role("button", name="Preview cleanup").click()
        expect(controls).to_contain_text("0 eligible for removal · 1 protected")
        expect(
            controls.get_by_role("button", name="Remove expired jobs", exact=True)
        ).to_be_disabled()
        controls.get_by_text("Cancel", exact=True).click()
        b.close()


def test_older_adzuna_county_labels_with_us_only(url, tmp_path):
    from sqlalchemy import create_engine
    from sqlalchemy.orm import Session

    from server.jobs import Job, ingest

    engine = create_engine("sqlite:///" + str(tmp_path / "jobforge.db"))
    with Session(engine) as db, db.begin():
        for i, changes in enumerate(
            [
                {},
                {"country": "CA"},
                {"manualEntry": True},
                {"manualFields": ["location"]},
                {"url": "https://www.adzuna.com.example.org/land/123"},
                {"source": "Lever"},
            ],
            1,
        ):
            job = Job(
                title="Network Engineer",
                company=f"Employer {i}",
                source="Adzuna",
                sector="Private",
                location="Seattle, King County",
                requisition=str(i),
                url=f"https://www.adzuna.com/land/{i}",
            )
            row, _ = ingest(db, job, [])
            row.body = dict(row.body, **changes)
    engine.dispose()
    with sync_playwright() as p:
        b = p.chromium.launch(executable_path=shutil.which("chromium"))
        page = b.new_page()
        page.set_default_timeout(5500)
        page.goto(url)
        page.get_by_text("Private Jobs", exact=True).first.click()
        listings = page.locator(".listing")
        expect(listings).to_have_count(1)
        expect(listings).to_contain_text("Employer 1")
        page.get_by_label("US only", exact=True).uncheck()
        expect(listings).to_have_count(6)
        b.close()


def test_clearance_and_reviewable_skill_evidence(url):
    with sync_playwright() as p:
        b = p.chromium.launch(executable_path=shutil.which("chromium"))
        page = b.new_page()
        page.set_default_timeout(5500)
        page.goto(url)
        page.evaluate(r"""async ()=>{
          const post=async (path,data)=>{
            const r=await fetch("/api/"+path,{method:"POST",headers:{"Content-Type":"application/json","X-JobForge":"1"},body:JSON.stringify(data)});
            if(!r.ok) throw Error(await r.text());
          };
          await post("profile",{name:"Test",verified:true,skills:"OpenVPN, VLANs, Firewall policies",experience:"Provided onsite technical support to hundreds of end users.\nManaged support tickets in Jira."});
          for (const [company,description] of Object.entries({
            Held:"Must possess active TS/SCI clearance.",
            Alternative:"Active US security clearance, or eligibility and willingness to obtain one.",
            Optional:"Preferred Qualifications:\n• Active DoD Secret security clearance.",
            Level:"Security clearance: Secret",
            Unneeded:"No active clearance required.",
            Current:"Current Secret clearance required."
          }))await post("jobs",{title:"Network Engineer",location:"Seattle, WA",company,sector:"Private",skills:"VPN, VLAN, Firewall",description});
          await post("jobs",{title:"IT Specialist",location:"Seattle, WA",company:"Agency",sector:"Federal",description:"Active security clearance required."});
        }""")
        page.reload()

        def visit(name):
            page.get_by_text(name, exact=True).first.click()

        visit("Private Jobs")
        toggle = page.get_by_label("Hide jobs requiring active clearance")
        expect(toggle).to_be_checked()
        expect(page.locator(".listing")).to_have_count(4)
        expect(page.locator(".listing").filter(has_text="Alternative")).to_have_count(1)
        visit("Federal Jobs")
        expect(page.locator(".listing")).to_have_count(0)
        toggle.uncheck()
        page.reload()
        visit("Private Jobs")
        expect(toggle).not_to_be_checked()
        expect(page.locator(".listing")).to_have_count(6)
        visit("Master Resume")
        for name in ["Customer Service", "Ticketing", "Help Desk", "Jira"]:
            page.get_by_role("button", name="Add " + name, exact=True).click()
        expect(page.get_by_role("button", name="Save verified version")).to_be_disabled()
        expect(page.locator(".tags")).to_contain_text("Customer Service")
        expect(page.get_by_text("4 unsaved skills", exact=True)).to_be_visible()
        page.reload()
        visit("Master Resume")
        expect(page.get_by_role("button", name="Add Customer Service")).to_be_visible()
        b.close()


def test_startup_and_ai_skill_review(url):
    with sync_playwright() as p:
        b = p.chromium.launch(executable_path=shutil.which("chromium"))
        page = b.new_page()
        page.set_default_timeout(6000)
        pending = []
        page.route("**/api/state", lambda route: pending.append(route), times=1)
        page.goto(url, wait_until="domcontentloaded")
        bar = page.get_by_role("progressbar", name="Loading workspace")
        expect(bar).to_be_visible()
        expect(page.locator("#startup img")).to_be_visible()
        page.wait_for_timeout(200)
        pending[0].continue_()
        expect(bar).to_be_hidden()
        page.evaluate("""async ()=>{
          for (const [path,data] of Object.entries({settings:{model:'local'},profile:{name:'Fixture',skills:'Linux',experience:'Resolved technical issues for clients.',verified:true}})){
           const r=await fetch("/api/"+path,{method:"POST",headers:{"Content-Type":"application/json","X-JobForge":"1"},body:JSON.stringify(data)});
           if(!r.ok)throw Error(await r.text());
          }
        }""")
        page.reload()
        page.get_by_text("Master Resume", exact=True).first.click()
        panel = page.locator(".aiSkills")

        def respond(route):
            assert "name" not in route.request.post_data_json
            route.fulfill(
                json=dict(
                    total=1,
                    reviewed=1,
                    suggestions=[
                        dict(
                            skill=k,
                            explanation="Identified technical issues.",
                            evidence=[
                                dict(source="Work", text="Resolved technical issues for clients.")
                            ],
                        )
                        for k in ["Problem Solving", "Customer Service"]
                    ],
                )
            )

        page.route("**/api/profile/skill-review", respond)
        panel.get_by_text("Review skills with Ollama").click()
        expect(panel).to_contain_text("Resolved technical issues")
        panel.get_by_text("Reject", exact=True).last.click()
        panel.get_by_text("Edit", exact=True).click()
        panel.get_by_label("Skill name").fill("Technical problem solving")
        expect(panel.get_by_role("heading", name="Technical problem solving")).to_be_visible()
        expect(panel.get_by_text("Why this skill was suggested")).to_be_visible()
        expect(panel.get_by_text("Evidence from your resume")).to_be_visible()
        panel.get_by_text("Add skill to draft", exact=True).click()
        expect(page.get_by_text("1 unsaved skill", exact=True)).to_be_visible()
        page.get_by_text("Go to verification").click()
        expect(page.get_by_label("I have verified the facts")).to_be_focused()
        expect(page.locator(".tags")).to_contain_text("Technical problem solving")
        expect(page.get_by_role("button", name="Save verified version")).to_be_disabled()
        page.reload()
        page.get_by_text("Master Resume", exact=True).first.click()
        expect(page.locator(".tags")).not_to_contain_text("Technical problem solving")
        expect(page.locator(".skillSaveNotice")).to_have_count(0)
        panel.get_by_text("Review skills with Ollama").click()
        panel.get_by_text("Add skill to draft", exact=True).first.click()
        page.get_by_text("Go to verification").click()
        page.get_by_label("I have verified the facts").check()
        page.get_by_role("button", name="Save verified version").click()
        expect(page.get_by_text("New profile version saved")).to_be_visible()
        expect(page.locator(".skillSaveNotice")).to_have_count(0)
        page.reload()
        page.get_by_text("Master Resume", exact=True).first.click()
        expect(page.locator(".tags")).to_contain_text("Problem Solving")
        b.close()


def test_history_select_across_pages(url):
    # Generate enough versions to exercise selections on both sides of a
    # page boundary. A filter change must clear hidden selections.
    with sync_playwright() as p:
        b = p.chromium.launch(executable_path=shutil.which("chromium"))
        page = b.new_page()
        page.set_default_timeout(5000)
        page.goto(url)
        page.evaluate("""async ()=>{
          async function post(path,data){
            const r=await fetch('/api/'+path,{method:'POST',headers:{'X-JobForge':'1','Content-Type':'application/json'},body:JSON.stringify(data)});
            if(!r.ok)throw Error(await r.text());
            return r.json()
          }
          await post('profile',{name:'Example',verified:true,skills:'Linux'});
          const id=await post('jobs',{company:'Example',title:'IT Specialist'});
          await post('jobs/'+id+'/prepare',{});
          for(let i=0;i<10;i++) await post('jobs/'+id+'/revision',{text:'Saved version '+i});
        }""")
        page.reload()

        def click(label):
            page.get_by_text(label, exact=True).first.click()

        click("Document History")
        checks = page.locator(".documentEntry input[type=checkbox]")
        expect(checks).to_have_count(10)
        page.get_by_label("Select this page").check()
        expect(page.get_by_text("10 selected", exact=True)).to_be_visible()
        page.get_by_label("Document type").select_option("Resume")
        expect(page.get_by_text("0 selected", exact=True)).to_be_visible()
        checks.first.check()
        click("Next")
        checks.first.check()
        click("Delete selected")
        click("Cancel")
        expect(page.get_by_text("2 selected", exact=True)).to_be_visible()
        click("Delete selected")
        click("Confirm deletion (2)")
        expect(checks).to_have_count(9)
        page.reload()
        click("Document History")
        expect(checks).to_have_count(10)
        expect(page.locator(".documentEntry").filter(has_text="Open draft")).to_have_count(1)
        b.close()


def test_bulk_queue_and_unread_notices(url):
    # Simulate old partial drafts and one regular review. Reading the bell
    # must leave all three jobs in the queue until an explicit status change.
    with sync_playwright() as p:
        browser = p.chromium.launch(executable_path=shutil.which("chromium"))
        page = browser.new_page()
        page.set_default_timeout(5000)
        page.goto(url)
        page.evaluate("""async()=>{
            async function post(path,data){
                const r=await fetch('/api/'+path,{method:'POST',headers:{'X-JobForge':'1','Content-Type':'application/json'},body:JSON.stringify(data)});
                if(!r.ok)throw Error(await r.text());
                return r.json()
            }
            for(let i=0;i<3;i++){
                const id=await post("jobs",{title:"IT Specialist "+i,company:"Employer "+i,location:"Albany, NY",source:i===2?"Lever":"Adzuna",description:"Linux support",sector:"Private"});
                await post("jobs/"+id,{status:"Ready for review"});
            }
        }""")
        page.reload()

        def click(label):
            page.get_by_text(label, exact=True).first.click()

        bell = page.get_by_label("Notifications", exact=True)
        modal = page.get_by_role("dialog")
        bell.click()
        expect(modal.locator(".batchPicker")).to_have_count(3)
        modal.locator(".batchPicker .result").first.click()
        expect(page.get_by_role("dialog", name="Job details")).to_be_visible()
        page.keyboard.press("Escape")
        page.reload()
        bell.click()
        expect(modal.locator(".batchPicker")).to_have_count(2)
        modal.get_by_text("Clear all", exact=True).click()
        expect(modal.get_by_text("No unread notifications.")).to_be_visible()
        page.reload()
        page.locator("nav button").filter(has_text="Application Queue").click()
        expect(page.locator(".bell i")).to_have_count(0)
        expect(page.locator(".jobRow")).to_have_count(3)
        click("Select partial (2)")
        expect(page.locator(".jobRow input:checked")).to_have_count(2)
        page.get_by_label("New job status").select_option("Discovered")
        click("Update status")
        click("Cancel")
        expect(page.locator(".jobRow")).to_have_count(3)
        click("Update status")
        click("Confirm update (2)")
        expect(page.locator(".jobRow")).to_have_count(1)
        expect(page.locator(".jobRow")).to_contain_text("Employer 2")
        click("Application Tracker")
        click("Kanban")
        expect(page.locator(".boardItem input.jobCheck")).to_have_count(3)
        click("Select partial (2)")
        page.get_by_label("New job status").select_option("Ready for review")
        click("Update status")
        click("Confirm update (2)")
        expect(page.locator(".bell i")).to_have_count(1)
        bell.click()
        expect(modal.locator(".batchPicker")).to_have_count(2)
        page.keyboard.press("Escape")
        click("Private Jobs")
        expect(page.locator(".listing input.jobCheck")).to_have_count(3)
        page.set_viewport_size({"width": 360, "height": 850})
        click("Select partial (2)")
        assert page.evaluate("document.documentElement.scrollWidth<=innerWidth")
        browser.close()


def test_enrichment_dashboard(url, tmp_path):
    from sqlalchemy import create_engine
    from sqlalchemy.orm import Session

    from server.enrichment_stats import PUBLIC, record
    from server.jobs import Job, ingest

    engine = create_engine("sqlite:///" + str(tmp_path / "jobforge.db"))
    with Session(engine) as db, db.begin():
        row = ingest(
            db,
            Job(
                source="Adzuna",
                company="Leidos",
                title="IT Engineer",
                description="Test excerpt",
                location="Boston, MA",
            ),
            [],
        )[0]
        row.body = dict(
            row.body,
            employerCheck=dict(
                attempts=1,
                state="retry",
                reason="HTTP 503 · Temporary provider failure",
                source=PUBLIC,
                after=time.time() + 3600,
            ),
        )
        record(db, [PUBLIC], PUBLIC, 4, 1)
    engine.dispose()
    # The test server disables external checks. Expose only the count panel
    # with its real API payload and leave all background work disabled.
    with sync_playwright() as p:
        browser = p.chromium.launch(executable_path=shutil.which("chromium"))
        page = browser.new_page(viewport={"width": 1240, "height": 840})

        def expose(route):
            result = route.fetch()
            route.fulfill(response=result, json={**result.json(), "available": True})

        page.route("**/api/job-management/descriptions", expose)
        page.goto(url)
        page.locator(".local").click()
        panel = page.locator(".employerChecks")
        expect(panel.get_by_text("Adzuna description enrichment")).to_be_visible()
        expect(panel).to_contain_text("No background checks are due.")
        expect(panel).to_contain_text("0 ready · 0 on cooldown")
        expect(panel.get_by_role("checkbox")).to_have_count(5)
        expect(panel.get_by_label("Include Adzuna public pages")).to_be_checked()
        panel.get_by_role("button", name="Retry scheduled").click()
        detail = panel.get_by_role("region", name="Enrichment details")
        expect(detail).to_contain_text("Next check after")
        expect(detail).to_contain_text("Leidos")
        # A document preview style previously made every job white and 54vh tall.
        row_ui = detail.get_by_role("article")
        expect(row_ui).to_have_css("background-color", "rgba(0, 0, 0, 0)")
        assert row_ui.bounding_box()["height"] < 160
        page.set_viewport_size({"width": 390, "height": 844})
        assert row_ui.evaluate("el => el.scrollWidth <= el.clientWidth")
        assert row_ui.bounding_box()["height"] < 320
        page.set_viewport_size({"width": 1240, "height": 840})
        panel.get_by_role("button", name=re.compile("HTTP 503")).click()
        expect(detail).to_contain_text("IT Engineer")
        panel.get_by_text("Source health", exact=True).click()
        expect(panel.locator(".sourceHealth")).to_contain_text("www.adzuna.com")
        expect(panel.locator(".sourceHealth")).to_contain_text("No active cooldown")
        panel.get_by_text("Source performance", exact=True).click()
        expect(panel.locator(".sourceRates")).to_contain_text("25.0%")
        hourly = panel.get_by_label("Background checks per hour")
        save = panel.get_by_role("button", name="Save hourly limit")
        expect(hourly).to_have_value("360")
        for value in ("", "0", "1.5", "1001"):
            hourly.fill(value)
            expect(save).to_be_disabled()
        hourly.fill("600")
        expect(save).to_be_enabled()
        expect(panel.get_by_role("button", name="Retry failed jobs")).to_be_disabled()
        expect(panel.get_by_role("button", name="Review possible matches")).to_be_visible()
        for width in [1240, 390]:
            page.set_viewport_size({"width": width, "height": 840})
            assert panel.evaluate("el=>el.scrollWidth <= el.clientWidth + 1")
        browser.close()


def test_recommended_preparation_controls(url):
    # A preview server may save preferences but cannot start a desktop worker.
    # Verify mobile fit, automation opt-in and persistence independently.
    with sync_playwright() as p:
        b = p.chromium.launch(executable_path=shutil.which("chromium"))
        page = b.new_page()
        page.goto(url)
        page.get_by_text("Recommended Jobs", exact=True).first.click()
        panel = page.locator(".prepPanel")
        toggle = panel.get_by_label("Automatically prepare recommended jobs")
        expect(toggle).not_to_be_checked()
        toggle.check()
        expect(panel.get_by_text("Saving turns on", exact=False)).to_be_visible()
        panel.get_by_label("Daily job limit").fill("4")
        panel.get_by_label("Tailoring mode").select_option("Aggressive")
        panel.get_by_text("Save preparation settings").click()
        expect(panel.get_by_text("Automatic · 0 of 4", exact=False)).to_be_visible()
        page.reload()
        page.get_by_text("Recommended Jobs", exact=True).first.click()
        expect(toggle).to_be_checked()
        expect(panel.get_by_label("Tailoring mode")).to_have_value("Aggressive")
        for width in [1260, 390]:
            page.set_viewport_size(dict(width=width, height=820))
            assert panel.evaluate("el=>el.scrollWidth<=el.clientWidth+1")
        b.close()


def test_federal_application_instructions(url):
    # Only explicit delivery instructions should produce an email badge.
    with sync_playwright() as p:
        browser = p.chromium.launch(executable_path=shutil.which("chromium"))
        page = browser.new_page()
        page.set_default_timeout(4500)
        page.goto(url)
        page.evaluate("""async ()=>{
          for (const [company,howToApply] of [
            ["Email agency","Email your resume to the following email address, hiring@example.org. Include REF44 in the subject line."],
            ["Online agency","Apply online. Do not email resumes. For questions about your application email help@example.org."],
            ["Direct agency","Do not apply through USAJOBS. Apply directly at the agency portal."]]){
            const r=await fetch("/api/jobs",{method:"POST",headers:{"Content-Type":"application/json","X-JobForge":"1"},body:JSON.stringify({title:"IT Specialist",source:"USAJOBS",sector:"Federal",location:"Boston, MA",country:"US",series:"2210",company,howToApply,description:"Duties\\nMaintain systems",documents:"Resume and transcript"})});
            if(!r.ok) throw Error(await r.text());
          }}""")
        page.reload()
        page.get_by_text("Federal Jobs", exact=True).first.click()
        listing = page.locator(".listingMain")
        expect(listing.filter(has_text="Email application")).to_have_count(1)
        expect(listing.filter(has_text="Direct application")).to_have_count(1)
        listing.filter(has_text="Email application").click()
        panel = page.locator(".federalApply")
        expect(panel.get_by_text("hiring@example.org", exact=False)).to_be_visible()
        expect(panel.get_by_text("Required documents", exact=True)).to_be_visible()
        expect(panel.get_by_text("Resume and transcript")).to_be_visible()
        browser.close()


def test_firefox_desktop_pairing_controls(url):
    # The preview server forbids pairing. Simulate only desktop state and
    # key issuance here. The API tests exercise real key rotation separately.
    with sync_playwright() as p:
        b = p.chromium.launch(executable_path=shutil.which("chromium"))
        page = b.new_page()
        page.set_default_timeout(5000)
        key = ""

        def desktop(route):
            state = route.fetch().json()
            route.fulfill(json={**state, "preview": False, "paired": bool(key)})

        def pair(route):
            nonlocal key
            key = "" if "revoke" in route.request.url else "fixture-token"
            route.fulfill(json=key)

        page.route("**/api/state", desktop)
        page.route("**/api/pair*", pair)
        page.add_init_script("navigator.clipboard.writeText=async t=>{window.copied=t}")
        page.goto(url)
        page.locator("header").get_by_role("button", name="Settings").click()
        page.locator("aside").get_by_text("Browser Extension", exact=True).click()
        page.get_by_text("Generate pairing key", exact=True).click()
        expect(page.get_by_label("Firefox pairing key")).to_have_attribute("type", "password")
        page.get_by_text("Copy pairing key", exact=True).click()
        page.wait_for_function("window.copied==='fixture-token'")
        page.get_by_text("Revoke", exact=True).click()
        expect(page.get_by_label("Firefox pairing key")).to_have_count(0)
        expect(page.get_by_text("Generate pairing key", exact=True)).to_be_visible()
        b.close()


def test_catalog_and_source_value(url, tmp_path):
    # Start with more than one catalog page. Identical text on separate
    # provider IDs must preserve both records across UI status changes.
    from datetime import date, timedelta

    from sqlalchemy import create_engine
    from sqlalchemy.orm import Session

    from server.db import add
    from server.jobs import Job, ingest

    engine = create_engine("sqlite:///" + str(tmp_path / "jobforge.db"))
    with Session(engine) as db, db.begin():
        for i in range(252):
            job = Job(
                title="Network Engineer" if i < 2 else f"IT Specialist {i}",
                company="Fixture",
                source="Lever" if i == 1 else "JSearch · Indeed",
                requisition=str(i),
                country="US",
                location="Boston, MA",
                salary="$40 per hour",
                description="Manage the regional network and provide technical support to offices in the area. Support Linux, DNS and network incident response.",
                posted=str(date.today() - timedelta(days=10 if i == 0 else 0)),
            )
            ingest(db, job, [])
        add(
            db,
            "source_stats",
            dict(
                provider="JSearch",
                date=str(date.today()),
                terms={"network": {"seen": 2, "added": 1}},
            ),
        )
    with sync_playwright() as play:
        b = play.chromium.launch(executable_path=shutil.which("chromium"))
        page = b.new_page(viewport={"width": 1440, "height": 940})
        page.set_default_timeout(6500)
        errors = []
        page.on("pageerror", lambda e: errors.append(e))
        pages = []
        page.on(
            "request", lambda req: pages.append(req.url) if "/api/catalog?" in req.url else None
        )
        page.goto(url)
        nav = page.locator("aside")
        nav.get_by_text("Source Analytics", exact=True).click()
        expect(page.get_by_text("JSearch · network", exact=True)).to_be_visible()
        assert len(pages) == 2
        page.get_by_label("JSearch monthly price").fill("25.10")
        page.get_by_text("Save prices", exact=True).click()
        expect(page.get_by_text("$0.10", exact=True).first).to_be_visible()
        assert len(pages) == 2
        nav.get_by_text("Private Jobs", exact=True).click()
        page.get_by_label("Search jobs", exact=True).first.fill("Network Engineer")
        expect(page.locator(".listing")).to_have_count(1)
        expect(page.locator(".listing")).to_contain_text("$83,200")
        expect(page.locator(".listing")).to_contain_text("Possible repost")
        page.get_by_label("Group duplicate listings").uncheck()
        expect(page.locator(".listing")).to_have_count(2)
        page.locator(".listingMain").first.click()
        page.get_by_text("2 listings · Possible repost", exact=True).first.click()
        expect(page.get_by_text("Review saved copy", exact=True)).to_be_visible()
        page.keyboard.press("Escape")
        page.locator("header").get_by_role("button", name="Settings").click()
        page.get_by_label("Default cover letter style").select_option("Confident")
        page.get_by_label("Second Ollama editing pass").uncheck()
        page.get_by_text("Save settings", exact=True).last.click()
        page.get_by_text("Settings saved", exact=True).wait_for()
        assert not errors
        b.close()


def test_recommendation_area_and_specialty(url):
    # Even at a zero threshold, another state and a missing core language
    # must not be recommended. All openings remain in the search pages.
    with sync_playwright() as p:
        browser = p.chromium.launch(executable_path=shutil.which("chromium"))
        page = browser.new_page()
        page.set_default_timeout(5500)
        page.goto(url)
        page.evaluate("""async ()=>{
          const post=async (path,data)=>{
            const r=await fetch("/api/"+path,{method:"POST",headers:{"Content-Type":"application/json","X-JobForge":"1"},body:JSON.stringify(data)});
            if(!r.ok) throw Error(await r.text());
          };
          await post("profile",{name:"Test",verified:true,skills:"Linux, DNS"});
          await post("settings",{threshold:0,base:"Peekskill, NY",radius:35,extras:""});
          for(const [company,location,mode,title] of [
            ["Near","White Plains, New York","Hybrid","IT Support"],
            ["Far","Seattle, WA","On-site","IT Support"],
            ["Online","Seattle, WA","Remote","IT Support"],
            ["Missing language","Peekskill, NY","On-site","COBOL Developer"]])
            await post("jobs",{title,company,location,mode,sector:"Private",skills:"Linux, DNS"});
        }""")
        page.reload()
        page.get_by_text("Recommended Jobs", exact=True).first.click()
        rows = page.locator(".jobRow")
        expect(rows).to_have_count(2)
        expect(rows.filter(has_text="Online")).to_have_count(1)
        page.get_by_text("Edit recommendation area").click()
        page.get_by_label("Include remote jobs").uncheck()
        page.get_by_role("button", name="Save area").click()
        expect(rows).to_have_count(1)
        expect(rows).to_contain_text("Near")
        page.get_by_text("Private Jobs", exact=True).first.click()
        expect(page.locator(".listing")).to_have_count(4)
        page.locator(".listingMain").filter(has_text="COBOL Developer").click()
        expect(page.get_by_text("Missing core evidence · COBOL")).to_be_visible()
        browser.close()


def test_private_perfect_scores_and_legacy_federal_copies(url):
    # A preferences-only raw score stays in diagnostics. A summary and
    # its exact official announcement should collapse even across title edits.
    with sync_playwright() as play:
        browser = play.chromium.launch(executable_path=shutil.which("chromium"))
        page = browser.new_page()
        page.set_default_timeout(5000)
        page.goto(url)
        page.evaluate("""async ()=>{
          const post=async(path,data)=>{
            const r=await fetch("/api/"+path,{method:"POST",headers:{"Content-Type":"application/json","X-JobForge":"1"},body:JSON.stringify(data)});
            if(!r.ok) throw Error(await r.text());
          };
          await post("profile",{name:"Test",verified:true,skills:"Linux"});
          await post("settings",{base:"Boston, MA",radius:35});
          const common={location:"Boston, MA",country:"US",sector:"Private",title:"IT Specialist"};
          for(let n=0;n<11;n++) await post("jobs",{...common,company:"Fixture "+n,source:"JSearch · Example",url:"https://www.fixture.example/job/"+n});
          for(const [source,company,description] of [
            ["JSearch · USAJobs","Federal summary","Introduction"],
            ["USAJOBS","Official agency","Duties and qualifications"]
          ]) await post("jobs",{...common,sector:"Federal",source,company,description,url:"https://www.usajobs.gov"+(source==="USAJOBS"?":443":"")+"/job/12345"});
        }""")
        page.reload()
        nav = page.locator("aside")
        nav.get_by_text("Source Analytics", exact=True).click()
        # The review includes both incomplete federal rows before grouping.
        review = page.get_by_text("Check descriptions · 13 above 75% before review")
        review.click()
        expect(page.get_by_label("Posting website").locator("option").nth(1)).to_have_text(
            "fixture.example (11)"
        )
        review.click()
        table = page.get_by_role("table", name="Private matches by website")
        expect(table.get_by_role("row")).to_have_count(2)
        expect(table.locator("td")).to_have_text(["11"] * 5)
        table.get_by_text("fixture.example").click()
        expect(page.get_by_text("fixture.example · 1–10 of 11")).to_be_visible()
        page.get_by_role("button", name="Next", exact=True).click()
        expect(page.get_by_text("fixture.example · 11–11 of 11")).to_be_visible()
        page.get_by_role("button", name=re.compile("IT Specialist · Fixture")).first.click()
        expect(page.get_by_text(re.compile("Scored on Location\\.")).first).to_be_visible()
        page.keyboard.press("Escape")
        nav.get_by_text("Private Jobs", exact=True).click()
        expect(page.locator(".listing").first).to_contain_text("Pay/location only")
        expect(page.locator(".listing").first).not_to_contain_text("100% match")
        nav.get_by_text("Federal Jobs", exact=True).click()
        expect(page.locator(".listing")).to_have_count(1)
        expect(page.locator(".listing")).to_contain_text("Official agency")
        page.get_by_label("Group duplicate listings").uncheck()
        expect(page.locator(".listing")).to_have_count(2)
        browser.close()
