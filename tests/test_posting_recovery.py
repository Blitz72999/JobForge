# Exercise saved-job updates with static documents and an isolated local database.

import json

import pytest
from fastapi import HTTPException
from fastapi.testclient import TestClient

from server import description_quality, main, preparation
from server import posting_recovery as recovery
from server.db import Session, add, get, rows
from server.jobs import Job, Settings, ingest, match

URL = "https://www.jobleads.com/us/job/it-specialist--" + "a" * 32
INTRO = "Our service desk is seeking a specialist to resolve incidents and help colleagues use their equipment."
FULL = (
    INTRO
    + """
Responsibilities
Support the team's workstations and document outages, troubleshooting steps and resolutions.
Respond to support requests by phone and in person. Work with senior staff to escalate unresolved issues.
Qualifications
Linux administration
DNS troubleshooting
Desired Skills
Python"""
)
PAYLOAD = dict(url=URL, title="IT Specialist", company="Fixture", description=FULL)
PROFILE = {"verified": True, "skills": "Linux"}
PREFS = Settings(base="Boston, MA", threshold=0, autonomy="Semi-autonomous").model_dump()


def seed(**changes):
    # Feed-origin jobs have provider metadata and can already have drafts.
    with Session.begin() as db:
        job = Job(
            title="IT Specialist",
            company="Fixture",
            location="Boston, MA",
            source="JSearch · JobLeads",
            url=URL + "?tracking=123",
            description=INTRO,
            skills="Linux",
        )
        row, _ = ingest(db, job, [])
        row.body = {
            **row.body,
            "notes": "keep",
            "drafts": {"Resume": {"version": 1}},
            "salary": "corrected",
            "manualFields": ["salary"],
            **changes,
        }
        return row.id


def test_extension_pairing_and_update():
    ident = seed()
    with Session.begin() as db:
        add(db, "pair", {"hash": main.digest("example")})
        row = get(db, "job", ident)
        result = match(row.body, PROFILE, PREFS)
        assert result["score"] is None and result["provisionalScore"] == 100
        assert preparation.score(row, PROFILE, PREFS, False) is None
        assert preparation.score(row, PROFILE, PREFS, True) is None
    c = TestClient(main.app, base_url="http://localhost:3000")
    endpoint = "/api/ext/description"
    assert c.post(endpoint, json=PAYLOAD).status_code == 403
    c.headers["Authorization"] = "Bearer example"
    assert c.post(endpoint + "/check", json={"url": URL}).json() == {"needed": True}
    assert c.post(endpoint, json=dict(PAYLOAD, company="Different")).json() == {"updated": False}
    assert c.post(endpoint, json=PAYLOAD).json() == {"updated": True}
    assert c.post(endpoint, json=PAYLOAD).json() == {"updated": False}
    assert c.post(endpoint + "/check", json={"url": URL}).json() == {"needed": False}
    with Session() as db:
        assert len(list(rows(db, "job"))) == 1
        j = get(db, "job", ident).body
        assert j["description"] == FULL and j["firstDescription"] == INTRO
        assert j["descriptionSource"] == "Firefox" and j["salary"] == "corrected"
        assert j["notes"] == "keep" and j["drafts"]["Resume"]["version"] == 1
        assert "Linux administration" in j["required"] and "Python" in j["preferred"]
        assert match(j, PROFILE, PREFS)["score"] is not None


def test_stable_routes_and_protection():
    assert recovery.identity(
        "https://www.linkedin.com/jobs/view/it-role-13579?track=x"
    ) == recovery.identity("https://linkedin.com/jobs/view/13579/")
    for url in (
        "https://linkedin.com/jobs/search/?currentJobId=13579",
        "https://jobleads.com/account",
        "http://jobleads.com/us/job/abc",
        "https://user@jobleads.com/us/job/abc",
        URL + "/apply",
    ):
        assert not recovery.identity(url)
    seed()
    with Session() as db:
        assert recovery.target(db, URL.replace("www.", "")) is not None
        assert recovery.target(db, URL + "a") is None
    seed()
    assert not recovery.save(recovery.Capture(**PAYLOAD), "Firefox")


@pytest.mark.parametrize(
    "changes",
    [
        {"manualFields": ["description"]},
        {"manualEntry": True},
        {"status": "Applied"},
        {"submitted": True},
        {"sector": "Federal"},
        {"description": FULL},
    ],
)
def test_untouched_rows(changes):
    seed(**changes)
    assert not recovery.save(recovery.Capture(**PAYLOAD), "Firefox")


def test_public_page_rules_and_sibling_sections(monkeypatch):
    url = "https://newyorkprofessionalgroup.com/careers/computer-support"
    ident = seed(url=url + "?ref=tracking")
    html = f"""<main><h1>IT Specialist</h1><h3>Description :</h3>
    <div itemprop="description">{INTRO}</div>
    <h3>Responsibilities :</h3><ul><li>{FULL.split("Responsibilities")[1].split("Qualifications")[0]}</li></ul>
    <h3>Desired Skills :</h3><p>Linux administration</p>
    <form><input>private answer</form><h3>Other jobs</h3><p>outside</p></main>"""
    allowed = False
    calls = []

    def read(host, path, delay=0):
        calls.append(path)
        assert host == "newyorkprofessionalgroup.com"
        if path == "/robots.txt":
            return "User-agent: *\nDisallow: " + ("/private" if allowed else "/")
        return html

    monkeypatch.setattr(recovery.pages, "read", read)
    with pytest.raises(HTTPException) as err:
        recovery.check_public(ident)
    assert err.value.status_code == 409 and calls == ["/robots.txt"]
    allowed = True
    assert recovery.check_public(ident) == {"updated": True}
    assert calls[-1] == "/careers/computer-support"
    with Session() as db:
        j = get(db, "job", ident).body
        assert "Linux administration" in j["preferred"]
        assert "private" not in j["description"] and "outside" not in j["description"]


def test_structured_pages_and_wrong_job():
    def html(data):
        return '<script type="application/ld+json">' + json.dumps(data) + "</script>"

    post = {
        "@type": "JobPosting",
        "title": "IT Specialist",
        "description": INTRO,
        "responsibilities": ["Provide technical support."],
        "qualifications": ["Linux", "DNS"],
    }
    assert "DNS" in recovery.parse_public(URL, html({"@graph": [post]})).description
    assert recovery.parse_public(URL, html([post, post])) is None
    assert recovery.parse_public(URL, html(dict(post, url=URL + "a"))) is None
    seed()
    for description in (FULL + "…", INTRO, FULL + " Sign in to view", FULL + " and"):
        assert not recovery.save(
            recovery.Capture(**dict(PAYLOAD, description=description)), "Firefox"
        )


def test_quality_decisions_dont_contaminate_cached_scores():
    j = Job(title="IT Specialist", company="Fixture", location="Boston, MA").model_dump()
    assert match(dict(j, description=FULL), PROFILE, PREFS)["score"] is None
    j.update(skills="Linux", source="JSearch · Example")
    for description in (
        "",
        INTRO,
        "A listing...",
        "Sign in to view the full job description",
        "x" * 3000 + " and",
    ):
        r = match(dict(j, description=description), PROFILE, PREFS)
        assert r["score"] is None and r["recommendation"] == "Review"
    assert match(dict(j, description=FULL), PROFILE, PREFS)["score"] == 100
    assert description_quality.issue(dict(j, source="Adzuna", description=FULL))


def test_linkedin_empty_listing_needs_company_and_matching_id():
    # LinkedIn can drop the title slug and tracking query on navigation.
    seed(
        url="https://www.linkedin.com/jobs/view/it-specialist-13579?trk=old",
        description="",
        source="JSearch · LinkedIn",
    )
    page = recovery.Capture(**dict(PAYLOAD, url="https://www.linkedin.com/jobs/view/13579"))
    assert not recovery.save(page.model_copy(update={"company": ""}), "Firefox")
    assert not recovery.save(page.model_copy(update={"url": page.url + "0"}), "Firefox")
    assert recovery.save(page, "Firefox")
