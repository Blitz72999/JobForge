# Use synthetic desktop data to check incremental synchronization, credit
# attribution and preservation of the user's decisions across feed refreshes.
from datetime import date, timedelta

import pytest
from fastapi.testclient import TestClient

from server import main, workflow
from server.db import Session, add, rows
from server.jobs import Job, Settings, ingest, match, same
from server.openings import annual_pay

TEXT = "Resolve support tickets for production Linux systems and monitor network operations across the regional offices for our technical services team."


def posting(**changes):
    return Job(
        **{
            "title": "Network Engineer",
            "company": "Example",
            "country": "US",
            "sector": "Private",
            "location": "Boston, MA",
            "description": TEXT,
            "url": "https://example.org/role",
            "source": "JSearch · Indeed",
            "requisition": "A",
            **changes,
        }
    )


@pytest.mark.parametrize(
    "amount,low,high",
    [
        ("$35 - $50/hr", 72800, 104000),
        ("$1,200 weekly", 62400, 62400),
        ("$5,000 per month", 60000, 60000),
        ("$200 daily", 52000, 52000),
        ("$2,000 biweekly", 52000, 52000),
        ("USD 85–110k", 85000, 110000),
        ("75000 - 112000 Per Year", 75000, 112000),
    ],
)
def test_annual_pay(amount, low, high):
    j = posting(salary=amount).model_dump()
    pay = annual_pay(j)
    assert (pay["low"], pay["high"]) == (low, high)
    assert j["salary"] == amount
    assert (
        match(j, {"skills": "Linux"}, Settings(minimum=high).model_dump())["scores"]["Salary"]
        == 100
    )


def test_units_and_incomplete_amounts():
    assert posting(description="Pay $37.50 an hour.").salary == "$37.50 an hour"
    assert annual_pay(dict(salary="$37.50", description="Pay $37.50 an hour."))["high"] == 78000
    for text in ("$40", "GBP 45000", "$35/hr to $100,000 per year", "Negotiable"):
        assert annual_pay(dict(salary=text)) is None


def test_incremental_pages_and_invalidation():
    with TestClient(main.app, base_url="http://localhost:3000") as c:
        c.get("/")
        c.headers.update({"X-JobForge": "1", "X-JobForge-Catalog": ""})
        with Session.begin() as db:
            ids = [ingest(db, posting(requisition=str(i)), [])[0].id for i in range(260)]
        state = c.get("/api/state").json()
        assert not state["jobs"]
        sync = state["catalog"]

        def pages(plan):
            seen = set()
            removed = set()
            after = plan["after"]
            n = 0
            while after < plan["until"]:
                page = c.get(
                    "/api/catalog", params=dict(after=after, key=plan["key"], until=plan["until"])
                ).json()
                assert after < page["after"] <= plan["until"]
                seen.update(j["id"] for j in page["jobs"])
                removed.update(page["removed"])
                after = page["after"]
                n += 1
            c.headers["X-JobForge-Catalog"] = plan["key"] + "." + str(after)
            return seen, removed, n

        assert pages(sync) == (set(ids), set(), 2)
        assert pages(c.get("/api/state").json()["catalog"]) == (set(), set(), 0)
        with Session.begin() as db:
            a, b = list(rows(db, "job", 2))
            db.delete(a)
            b.body = dict(b.body, saved=True)
        assert pages(c.get("/api/state").json()["catalog"]) == ({b.id}, {a.id}, 1)
        c.post("/api/settings", json={"minimum": 95000}).raise_for_status()
        assert c.get("/api/state").json()["catalog"]["reset"]
        assert (
            c.get(
                "/api/catalog", params=dict(after=0, until=sync["until"], key=sync["key"])
            ).status_code
            == 409
        )


def test_repeat_links_repost_and_preservation():
    today = date.today()
    old = str(today - timedelta(days=14))
    newer = posting(posted=str(today))
    with Session.begin() as db:
        existing = []
        row, _ = ingest(db, posting(posted=old), existing)
        row.body = dict(row.body, notes="Keep", drafts={"Resume": {"text": "Reviewed"}})
        for _ in range(2):
            assert not ingest(db, newer, existing)[1]
            assert not ingest(
                db,
                posting(source="Lever", url="https://example.org/other", description=TEXT * 3),
                existing,
            )[1]
        assert len(row.body["copies"]) == len(row.body["reposts"]) == 1
        assert row.body["notes"] == "Keep" and row.body["description"] == TEXT
        assert row.body["drafts"]["Resume"]["text"] == "Reviewed"
        assert ingest(db, posting(requisition="B"), existing)[1]
        assert not same(
            newer.model_dump(),
            posting(
                source="Lever",
                url="https://example.org/3",
                description="A different team and project",
            ).model_dump(),
        )


def test_enhanced_scoring_and_dates():
    job = posting(
        required="3 years of Linux experience required.",
        preferred="Kubernetes preferred",
        skills="Linux, Kubernetes, VPN, Customer Service, Help Desk",
    ).model_dump()
    p = {
        "verified": True,
        "projects": "Set up an OpenVPN server.",
        "experience": "Resolved IT tickets and assisted end users.",
        "roles": [
            dict(start="2020-01", end="2020-12", description="Linux support"),
            dict(start="2020-07", end="2021-06", title="Linux administrator"),
        ],
    }
    s = Settings().model_dump()
    r = match(job, p, s)
    assert r["durations"] == [dict(skill="Linux", months=18, required=36)]
    assert r["skillGaps"] == ["Kubernetes"] and r["scores"]["Skills"] == 100
    assert r["scores"]["Experience"] == 50
    assert any(a["skill"] == "VPN" and "OpenVPN" in a["text"] for a in r["evidenceLinks"])
    assert "VPN" in match(job, dict(p, projects="No OpenVPN experience"), s)["skillGaps"]
    assert match(dict(job, source="Adzuna"), p, s)["confidence"] == "Limited"
    assert not match(dict(job, sector="Federal"), p, s)["durations"]


def test_source_accounting_without_network(monkeypatch):
    monkeypatch.setattr(workflow, "fetch", lambda *_: [posting(source="Lever")])
    with TestClient(main.app, base_url="http://localhost:3000") as c:
        c.get("/")
        c.headers["X-JobForge"] = "1"
        settings = Settings(boards="Lever example").model_dump()
        for _ in range(2):
            workflow.discover(settings, keyword="network", sector="Private")
        with Session.begin() as db:
            add(db, "source_stats", dict(date="2000-01-01", provider="old", terms={}))
        report = c.get("/api/source-analytics").json()
        assert len(report["runs"]) == 2
        assert sum(x["terms"]["network"]["added"] for x in report["runs"]) == 1
        assert report["usage"]["JSearch"]["period"] == 0


def test_upgrade_existing_job_store(tmp_path):
    # Exercise the real prior schema without using an existing workspace.
    # This isolated child loads paths only after its data root is set.
    import os
    import subprocess
    import sys

    subprocess.run(
        [
            sys.executable,
            "-c",
            """
from alembic import command,config
from server.db import Session,add,migrate,rows,ROOT
from server.catalog import plan,page
from server.jobs import Settings,Job
command.upgrade(config.Config(str(ROOT / 'alembic.ini')),'001')
with Session.begin() as db:
    job=Job(title='IT support',company='Fixture').model_dump()
    job.update(notes='Keep',status='Discovered',drafts={'Resume':{'text':'Original'}})
    r=add(db,'job',job)
    add(db,'file',{'name':'file.txt'},data=b'binary')
    # A saved JSearch job must change lanes without losing application history.
    federal=dict(job,source='JSearch · USAJobs',sector='Private',manualEntry=False)
    item=add(db,'job',federal)
    corrected=add(db,'job',dict(federal,manualFields=['sector']))
    ids=(r.id,item.id,corrected.id)
migrate()
migrate()
with Session.begin() as db:
    s=plan(db,'',{},Settings().model_dump())
    assert page(db,0,s['until'])['jobs'][0]['drafts']==job['drafts']
    by_id={record.id:record.body for record in rows(db,'job')}
    assert by_id[ids[0]]==job
    assert by_id[ids[1]]==dict(federal,sector='Federal')
    assert by_id[ids[2]]['sector']=='Private'
    assert rows(db,'file').first().data==b'binary'
""",
        ],
        env=dict(os.environ, JOBFORGE_DATA=str(tmp_path)),
        check=True,
    )
