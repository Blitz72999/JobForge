# Check the Firefox assistant's mapping decisions, history row choices and sidebar behavior
# using controlled inputs.
"""Simulated employer pages and a Firefox API harness. Never visit a live application."""

import os
import shutil
from pathlib import Path

import pytest
from playwright.sync_api import expect, sync_playwright


@pytest.fixture(scope="module")
def browser():
    with sync_playwright() as p:
        b = (
            p.firefox.launch()
            if os.getenv("JF_FIREFOX")
            else p.chromium.launch(executable_path=shutil.which("chromium"))
        )
        yield b
        b.close()


def fixture(browser, host, body):
    page = browser.new_page()
    page.set_default_timeout(4500)
    page.route(
        "**/*",
        lambda route: route.fulfill(
            content_type="text/html",
            body="<form onsubmit='window.sent=true;return false'>"
            + body
            + "<button>Submit</button></form>",
        ),
    )
    page.goto("https://" + host + ".test/apply")
    page.evaluate("window.browser={runtime:{onMessage:{addListener:f=>window.call=f}}}")
    page.add_script_tag(path="extension/content.js")
    page.add_script_tag(path="extension/mapping.js")
    return page


@pytest.mark.parametrize(
    "host,name,markup",
    [
        (
            "myworkdayjobs",
            "Workday",
            '<div data-automation-id="formField-name"><div data-automation-id="formFieldLabel">Given name</div>',
        ),
        (
            "greenhouse",
            "Greenhouse",
            '<div class="field"><span class="field-label">Given name</span>',
        ),
        (
            "lever.co",
            "Lever",
            '<div class="application-question"><div class="application-label">Given name</div>',
        ),
        (
            "ashbyhq",
            "Ashby",
            '<div class="ashby-application-form-field-entry"><div class="ashby-application-form-question-title">Given name</div>',
        ),
        ("icims", "iCIMS", '<div class="iCIMS_Field"><div class="iCIMS_Label">Given name</div>'),
    ],
)
def test_adapter(browser, host, name, markup):
    page = fixture(browser, host, markup + "<input required></div>")
    info = page.evaluate("call({type:'review'})")
    assert info["application"] and info["source"] == name
    assert info["fields"][0]["missing"] and info["fields"][0]["label"] == "Given name"
    page.evaluate("document.querySelector('input').setAttribute('aria-label','Citizenship')")
    assert page.evaluate("call({type:'apply',entries:[{id:0,text:'Chris'}]})")["skipped"] == 1
    assert not page.locator("input").input_value()
    page.close()


def test_history_choices_and_limits(browser):
    page = fixture(
        browser,
        "workday",
        """<fieldset><legend>Work experience 1</legend><label>Job title<input></label><label>Company<input></label><label>Start year<input></label></fieldset>
    <fieldset><legend>Work experience 2</legend><label>Company<input></label></fieldset>
    <fieldset><legend>Education</legend><label>School<input></label><label>Degree<input role="combobox" aria-controls="list"></label>
    <div role="listbox" id="list"><div role="option" onclick="document.querySelector('[role=combobox]').value='BS'">BS</div></div></fieldset>
    <label>Why? (10 words)<textarea maxlength="50" required></textarea></label>
    <label>Attach resume<input type="file" required></label><label>Work authorization<input required></label>""",
    )
    info = page.evaluate("call({type:'review'})")
    f = info["fields"]
    assert [x["row"] for x in f[:4]] == [0, 0, 0, 1]
    assert f[6]["words"] == 10 and f[6]["characters"] == 50
    assert f[7]["missing"] and f[8]["sensitive"]
    values = page.evaluate(
        """fs=>fs.map(f=>suggest(f,{fields:{name:"Taylor Example",roles:[{title:"Analyst",employer:"Company A",start:"2023-01"},{employer:"Company B"}],schools:[{school:"Tech",degree:"BS"}]},answers:[]}))""",
        f,
    )
    assert values[:6] == ["Analyst", "Company A", "2023", "Company B", "Tech", "BS"]
    result = page.evaluate(
        "vals=>call({type:'apply',entries:vals.map((text,id)=>({id,text}))})",
        values[:6] + ["x " * 30, "/tmp/private", "yes"],
    )
    assert result == {"filled": 6, "skipped": 3}
    assert page.get_by_role("combobox").input_value() == "BS" and not page.evaluate("window.sent")
    page.close()


def test_sidebar(browser):
    page = fixture(
        browser,
        "greenhouse",
        '<h2>My application</h2><label>First name<input required></label><label>Why this role?<textarea required maxlength="35"></textarea></label><label>Citizenship<input required></label>',
    )
    panel = browser.new_page()
    panel.set_default_timeout(6000)
    panel.route(
        "**/*",
        lambda route: route.fulfill(
            content_type="text/html",
            body=Path("extension/sidebar.html").read_text().split("<script")[0],
        ),
    )
    panel.goto("https://assistant.test/")
    panel.expose_function("message", lambda msg: page.evaluate("m=>call(m)", msg))
    panel.evaluate("""()=>{
        window.saved={};window.batch=null;
        window.browser={tabs:{query:async()=>[{id:24}],sendMessage:async(_,msg)=>window.message(msg)},storage:{local:{get:async()=>({...window.saved,token:'paired'}),set:async x=>Object.assign(window.saved,x)}}};
        window.fetch=async(url,opt)=>({ok:true,json:async()=>{
            if(url.endsWith('/jobs'))return [{id:3,title:'Support',company:'Example',documents:['Resume']}];
            if(url.includes('/profile?job=3'))return {fields:{name:'Taylor Example'},answers:[]};
            if(url.endsWith('/screen'))return {answer:'I enjoy supporting users.',method:'Ollama',evidence:['IT Support']};
            if(url.endsWith('/review'))window.batch=JSON.parse(opt.body);
        }})
    }""")
    panel.add_script_tag(path="extension/bridge.js")
    panel.add_script_tag(path="extension/mapping.js")
    panel.add_script_tag(path="extension/sidebar.js")
    panel.get_by_text("Application detected", exact=False).wait_for()
    panel.locator("#connect").click()
    panel.locator("#filter").fill("no match")
    expect(panel.locator("#job")).to_contain_text("No matching jobs")
    panel.locator("#filter").fill("example support")
    panel.locator("#job").select_option("3")
    panel.locator("#scan").click()
    panel.get_by_text("3 required fields empty", exact=False).wait_for()
    panel.get_by_text("Draft unanswered questions").click()
    expect(panel.locator("textarea")).to_have_value("I enjoy supporting users.")
    assert panel.locator("input[type=checkbox]").count() == 2
    for box in panel.locator("input[type=checkbox]").all():
        box.check()
    panel.get_by_text("Save reviewed answers for reuse").click()
    panel.wait_for_function("window.batch!==null")
    assert panel.evaluate("window.batch.items[0].job") == 3
    panel.get_by_text("Fill selected fields").click()
    panel.get_by_text("Filled 2", exact=False).wait_for()
    assert page.locator("textarea").input_value() == "I enjoy supporting users."
    assert page.locator("input").last.input_value() == "" and not page.evaluate("window.sent")
    page.locator("h2").evaluate("h=>h.textContent='Education'")
    panel.get_by_text("New step detected", exact=False).wait_for()
    panel.locator("#scan").click()
    panel.get_by_text("2 distinct steps", exact=False).wait_for()
    panel.close()
    page.close()


def test_pair_on_restricted_page_and_keep_working_key(browser):
    # A restricted tab cannot run content.js, but the popup must still be
    # able to validate a key and explain an import-only connection.
    page = browser.new_page()
    page.set_default_timeout(4500)
    page.set_content(Path("extension/popup.html").read_text().split("<script")[0])
    page.evaluate("""()=>{
        window.saved={};
        window.browser={tabs:{query:async()=>[{id:2}],executeScript:async()=>{throw Error()}},
          storage:{local:{get:async()=>window.saved,set:async v=>Object.assign(window.saved,v)}}};
        window.fetch=async(url,opts)=>{
          if(url!=="http://localhost:3000/api/ext/status"||opts.method!=="GET"||
             opts.redirect!=="error"||opts.credentials!=="omit") throw Error();
          return {ok:opts.headers.Authorization==='Bearer fixture',status:403,
            json:async()=>({paired:true,autofill:false,verified:false})}
        }
    }""")
    page.add_script_tag(path="extension/bridge.js")
    page.add_script_tag(path="extension/popup.js")
    expect(page.locator("#status")).to_contain_text("Page access unavailable")
    page.locator("#key").fill(" fixture ")
    page.locator("#save").click()
    expect(page.locator("#connection")).to_contain_text("Imports ready")
    expect(page.locator("#key")).to_have_value("")
    page.locator("#pair summary").click()
    page.locator("#key").fill("bad")
    page.locator("#save").click()
    expect(page.locator("#connection")).to_contain_text("key rejected")
    assert page.evaluate("saved.token") == "fixture"
    page.locator("#test").click()
    expect(page.locator("#connection")).to_contain_text("Imports ready")
    page.close()


def test_contact_parts_and_embedded_fields(browser):
    page = fixture(
        browser,
        "example",
        """
        <label>Middle name<input></label><label>Surname<input></label>
        <label>City<input></label><label>State<input></label><label>Zip<input></label>
        <label>Address line 1<input></label>
        <div id="contact"></div><iframe srcdoc="<label>GitHub<input></label>"></iframe>""",
    )
    page.evaluate("""document.querySelector('#contact').attachShadow({mode:'open'}).innerHTML =
        '<label>LinkedIn<input></label>'""")
    values = page.evaluate("""async()=>{
        const fields={name:'Test Middle Person',location:'Example, NY 12345',
          links:'linkedin.com/in/test | github.com/test'};
        return Object.fromEntries((await call({type:'scan'})).map(f=>
            [f.label,suggest(f,{fields, answers:[]})]))
    }""")
    assert values == {
        "Middle name": "Middle",
        "Surname": "Person",
        "City": "Example",
        "State": "NY",
        "Zip": "12345",
        "Address line 1": "",
        "LinkedIn": "linkedin.com/in/test",
        "GitHub": "github.com/test",
    }
    page.close()
