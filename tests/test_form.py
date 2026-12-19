# Exercise the extension against fixture pages to check field detection, posting capture and
# the review step before filling.
import os
import shutil

from playwright.sync_api import sync_playwright


def launch(p):
    # Run identical posting and form fixtures in either browser engine.
    if os.getenv("JF_FIREFOX"):
        return p.firefox.launch()
    return p.chromium.launch(executable_path=shutil.which("chromium"))


def test_form():
    with sync_playwright() as p:
        b = launch(p)
        page = b.new_page()
        page.set_content(
            """<form onsubmit="window.sent=true;return false"><label>First name<input></label><label>Disability<input></label><label>I agree<input type=checkbox></label><label>Available<select><option>No</option><option>Yes</option></select></label><button>Submit</button></form>"""
        )
        page.evaluate("window.browser={runtime:{onMessage:{addListener:f=>window.call=f}}}")
        page.add_script_tag(path="extension/content.js")
        page.add_script_tag(path="extension/mapping.js")
        answers = page.evaluate(
            """async()=>{const fields=await call({type:'scan'});return fields.map(f=>suggest(f,{fields:{name:'Test User'},answers:[{question:'Available',answer:'Yes'},{question:'I agree',answer:'Yes'},{question:'Disability',answer:'Yes'}]}))}"""
        )
        assert answers == ["Test", "", "", "Yes"]
        page.evaluate("call({type:'apply',entries:[{id:0,text:'Test'},{id:3,text:'Yes'}]})")
        assert (
            page.locator("input").first.input_value() == "Test"
            and page.locator("select").input_value() == "Yes"
            and not page.evaluate("window.sent")
        )
        b.close()


def test_posting_qualifications():
    with sync_playwright() as p:
        b = launch(p)
        page = b.new_page()
        page.route(
            "**/*",
            lambda r: r.fulfill(
                content_type="text/html",
                body="""<main><h1>IT Specialist</h1><div id="overview">Full-time</div><div id="qualifications">Specialized experience with Linux</div></main><script type="application/ld+json">{"@type":"JobPosting","description":"<p>Summary</p><p>Job duties</p>"}</script>""",
            ),
        )
        page.goto("https://usajobs.test/")
        page.evaluate("window.browser={runtime:{onMessage:{addListener:f=>window.call=f}}}")
        page.add_script_tag(path="extension/content.js")
        job = page.evaluate("call({type:'posting'})")
        assert "Linux" in job["specialized"] and "Summary\nJob duties" in job["description"]
        b.close()


def test_generic_selected_text_and_salary():
    with sync_playwright() as p:
        b = launch(p)
        page = b.new_page()
        page.set_content("""<article>Unrelated text<p>Required Linux administration and network experience</p></article>
        <script type="application/ld+json">{"@graph":[{"@type":["JobPosting"],"title":"IT Specialist","hiringOrganization":{"name":"Fixture"},"baseSalary":{"currency":"USD","value":{"minValue":80000,"maxValue":95000,"unitText":"YEAR"}}}]}</script>""")
        page.evaluate("window.browser={runtime:{onMessage:{addListener:f=>window.call=f}}}")
        page.add_script_tag(path="extension/content.js")
        page.evaluate("window.getSelection().selectAllChildren(document.querySelector('p'))")
        job = page.evaluate("call({type:'posting'})")
        assert job["description"] == "Required Linux administration and network experience"
        assert job["salary"] == "USD 80000 - 95000 YEAR" and job["company"] == "Fixture"
        b.close()


def test_popup_quick_import_and_fallback():
    from pathlib import Path

    with sync_playwright() as p:
        browser = launch(p)
        page = browser.new_page()
        page.set_content(Path("extension/popup.html").read_text().split("<script")[0])
        page.evaluate("""()=>{
          window.browser={tabs:{query:async()=>[{id:1}],executeScript:async()=>{},sendMessage:async(_,msg)=>msg.type==="source"?"Company":window.post,create:async({url})=>window.destination=url},storage:{local:{get:async()=>({token:"fixture"})}}}
          window.fetch=async(url,options)=>{
            if(url.endsWith("/status"))return {ok:true,json:async()=>({paired:true,autofill:true,verified:true})};
            window.captured=JSON.parse(options.body);return {ok:true,json:async()=>({id:24})}}
          window.post={title:"IT Specialist",company:"Example",url:"https://example.org/24",description:"Linux skills"}
        }""")
        page.add_script_tag(path="extension/bridge.js")
        page.add_script_tag(path="extension/popup.js")
        page.locator("#quick").click()
        page.wait_for_function("window.destination==='http://localhost:3000/#job/24'")
        assert page.evaluate("window.captured.title") == "IT Specialist"
        page.evaluate("window.post.company=''")
        page.locator("#quick").click()
        page.get_by_label("company").fill("Other")
        page.get_by_text("Open in JobForge to tailor").click()
        page.wait_for_function("window.captured.company==='Other'")
        browser.close()


def test_capture_sections_after_short_description():
    # The employer puts its application form in the next column. Its
    # contents and unrelated listings must stay outside the captured text.
    with sync_playwright() as p:
        b = launch(p)
        page = b.new_page()
        page.set_content("""
            <main><h1>Computer Support</h1><h3>Description :</h3>
            <div itemprop="description">Help desk support.</div>
            <h3>Responsibilities :</h3><ul><li>Record every ticket.</li><li>Help customers by phone.</li></ul>
            <h3>Desired Skills :</h3><ul><li>Independent work</li></ul>
            <form>Private note<textarea>Private form</textarea></form>
            <h3>Other openings</h3><p>Unrelated role</p></main>
            <script type="application/ld+json">{"@type":"JobPosting","description":"Help desk support.",
            "responsibilities":["Record every ticket."],"qualifications":"<p>Basic networking</p>"}</script>
        """)
        page.evaluate("window.browser={runtime:{onMessage:{addListener:f=>window.call=f}}}")
        page.add_script_tag(path="extension/content.js")
        text = page.evaluate("call({type:'posting'})")["description"]
        assert "Independent work" in text and "Help customers by phone." in text
        assert "Basic networking" in text and text.count("Record every ticket.") == 1
        assert "Private" not in text and "Unrelated role" not in text
        b.close()
