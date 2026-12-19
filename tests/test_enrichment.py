# Check how matching local records improve short postings. Verify that the update reuses stored
# text without calling another provider.
from threading import Event

import httpx
import pytest
from fastapi.testclient import TestClient

from server import aggregators, enrichment, main, preparation, workflow
from server.db import Session, rows
from server.jobs import Job, Settings, ingest

INTRO = "Maintain the regional data center and support the operations team across three sites."
LONG = (
    INTRO
    + """
Qualifications:
5 years of experience in network engineering
Linux and DNS
Preferred skills:
Kubernetes
Benefits:
Health insurance and paid leave. Travel up to 15%."""
)


def posting(source="Adzuna", **overrides):
    ad = source == "Adzuna"
    data = dict(
        source=source,
        title="Network Engineer",
        company="Fixture",
        location="Boston, MA",
        country="US",
        sector="Private",
        requisition="987" if ad else "abc",
        description=INTRO if ad else LONG,
        url="https://example.org/" + ("short" if ad else "long"),
    )
    return Job(**{**data, **overrides})


def seed(db, *jobs):
    return [ingest(db, job, [])[0] for job in jobs]


@pytest.mark.parametrize(
    "source", ["Greenhouse", "Lever", "Ashby", "SmartRecruiters", "JSearch · Indeed"]
)
def test_local_matches_reparse_and_rescore_without_provider_calls(source, monkeypatch):
    monkeypatch.setattr(
        aggregators.httpx, "get", lambda *a, **kw: pytest.fail("unexpected request")
    )
    with TestClient(main.app, base_url="http://localhost:3000") as c:
        c.get("/")
        c.headers["X-JobForge"] = "1"
        c.post(
            "/api/profile", json={"name": "Test", "verified": True, "skills": "Linux, DNS"}
        ).raise_for_status()
        with Session.begin() as db:
            row, other = seed(
                db,
                posting(
                    appointment="Permanent",
                    salary="$80000",
                    description=INTRO + " Python required.",
                ),
                posting(source, company="Fixture, Inc.", location="Boston, Massachusetts, US"),
            )
            row.body = dict(
                row.body,
                manualFields=["travel"],
                travel="N/A",
                saved=True,
                notes="Keep",
                drafts={"Resume": {"text": "existing"}},
                history=[{"status": "Shortlisted"}],
                analysis={"stale": True},
                category="Wrong",
                level="Wrong",
            )

        def read():
            return next(j for j in c.get("/api/state").json()["jobs"] if j["id"] == row.id)

        before = read()
        path = "/api/job-management/enrich"
        assert c.post(path, json={}).json()["updated"] == 1
        j = read()
        assert j["enrichment"] == dict(source=source, excerpt=before["description"])
        assert j["fullDescription"] and j["description"] == LONG
        assert j["report"]["score"] != before["report"]["score"]
        assert "DNS" in j["skills"] and "Python" not in j["skills"]
        assert "5 years" in j["experience"] and "Linux" in j["required"]
        assert j["preferred"] == "Kubernetes"
        assert not j["category"] and not j["level"] and j["analysis"] is None
        for field in (
            "id",
            "stamp",
            "travel",
            "appointment",
            "salary",
            "url",
            "source",
            "requisition",
            "notes",
            "saved",
            "history",
            "drafts",
        ):
            assert j[field] == before[field]
        assert c.post(path, json={}).json()["total"] == 0 and read() == j
        c.post(
            f"/api/jobs/{row.id}/description", json={"description": "User supplied complete text."}
        ).raise_for_status()
        assert read()["enrichment"] == {"excerpt": before["description"]}
        with Session() as db:
            assert not list(rows(db, "usage_JSearch")) and not list(rows(db, "usage_Adzuna"))


def test_incoming_duplicate_uses_only_the_requested_page(monkeypatch):
    requests = []

    def fake(url, **kwargs):
        requests.append(url)
        return httpx.Response(
            200,
            request=httpx.Request("GET", url),
            json={
                "status": "OK",
                "data": [
                    {
                        "job_title": "Network Engineer",
                        "employer_name": "Fixture",
                        "job_city": "Boston",
                        "job_state": "MA",
                        "job_country": "US",
                        "job_id": "opaque-id",
                        "job_description": LONG,
                        "job_apply_link": "https://example.org/apply",
                        "job_publisher": "LinkedIn",
                    }
                ],
            },
        )

    monkeypatch.setattr(aggregators.httpx, "get", fake)
    monkeypatch.setattr(aggregators.keyring, "get_password", lambda *a: "fixture")
    with Session.begin() as db:
        seed(db, posting())
    s = Settings(boards="", JSearch=True, JSearchPages=1, JSearchRecentFirst=False).model_dump()
    result = workflow.discover(s, sector="Private")
    assert (
        not result["errors"]
        and result["count"] == 0
        and "1 already imported" in result["reports"][0]
    )
    with Session.begin() as db:
        (row,) = rows(db, "job")
        assert row.body["enrichment"]["source"] == "JSearch · LinkedIn"
        assert row.body["description"] == LONG
        assert enrichment.enrich(db)["updated"] == 0
        assert aggregators.usage(db, "JSearch") == dict(today=1, period=1)
        assert not list(rows(db, "usage_Adzuna"))
    assert len(requests) == 1 and "openwebninja" in requests[0]


def test_ambiguous_cross_board_duplicates_and_conflicting_references(monkeypatch):
    with Session.begin() as db:
        seed(db, posting())
    monkeypatch.setattr(
        workflow,
        "fetch",
        lambda line, keyword: [posting(line.split()[0], description=LONG + " " + line)],
    )
    result = workflow.discover(
        Settings(boards="Greenhouse one\nLever two").model_dump(), sector="Private"
    )
    assert result["count"] == 0 and not result["errors"]
    with Session.begin() as db:
        (row,) = rows(db, "job")
        assert row.body["description"] == INTRO
        assert "Multiple" in row.body["enrichment"]["reason"]
        assert enrichment.enrich(db)["review"] == 1
        row.body = dict(row.body, description="Requisition ID: R-33. " + INTRO)
        wrong = posting("Lever", description="Job ID: R-44. " + LONG).model_dump()
        right = posting("Ashby", description="Job number: R-33. " + LONG).model_dump()
        assert enrichment.enrich(db, [wrong])["review"] == 1
        assert enrichment.enrich(db, [wrong, right])["updated"] == 1
        assert row.body["enrichment"]["source"] == "Ashby"


def test_weak_matches_and_protected_jobs():
    with Session.begin() as db:
        (row,) = seed(db, posting())
        for kw in [
            dict(location="Lowell, MA"),
            dict(location="Boston, VA"),
            dict(country="CA"),
            dict(company="Different"),
            dict(title="Junior Network Engineer"),
            dict(description=LONG + "…"),
            dict(description=INTRO + " short"),
        ]:
            assert enrichment.enrich(db, [posting("Greenhouse", **kw).model_dump()])["updated"] == 0
            assert "enrichment" not in row.body
        short = row.body
        for change in [
            dict(manualEntry=True),
            dict(applied="2026-01-01"),
            dict(submitted={"status": "Applied"}),
            dict(status="Archived"),
            dict(fullDescription=True),
            dict(manualFields=["description"]),
        ]:
            row.body = {**short, **change}
            assert enrichment.enrich(db, [posting("Lever").model_dump()])["total"] == 0
            assert row.body["description"] == INTRO
        row.body = dict(short, location="Remote", description="Join our team.")
        donor = posting("Lever", location="Remote").model_dump()
        assert enrichment.enrich(db, [donor])["review"] == 1
        row.body = dict(row.body, requisition="abc")
        assert enrichment.enrich(db, [donor])["updated"] == 0
        row.body = dict(row.body, description="Requisition ID R-221")
        donor["requisition"] = "R-221"
        assert enrichment.enrich(db, [donor])["updated"] == 1


@pytest.mark.parametrize("excerpt", [INTRO, "Join our team."])
def test_new_adzuna_uses_saved_board_before_scheduled_drafts(monkeypatch, excerpt):
    from datetime import date, timedelta

    today = date.today()
    with Session.begin() as db:
        seed(db, posting("Lever", company="Fixture Inc.", posted=str(today - timedelta(days=2))))
        workflow.add(db, "profile", {"verified": True, "skills": "Linux, DNS"})
    s = Settings(
        boards="", Adzuna=True, scheduleApis=True, threshold=0, autonomy="Semi-autonomous"
    ).model_dump()
    monkeypatch.setattr(
        workflow,
        "private_search",
        lambda *a, **kw: ([posting(posted=str(today), description=excerpt)], 1, False),
    )
    with Session.begin() as db:
        workflow.add(db, "settings", s)
    monkeypatch.setattr(
        preparation, "match", lambda *a: dict(score=99, recommendation="Apply", nearby=True)
    )
    generated = []

    def compose(p, j, s, opt):
        if j["source"] == "Adzuna":
            generated.append(j["description"])
        return dict(kind=opt.kind, approved=False, text="Fixture")

    monkeypatch.setattr(preparation, "compose", compose)
    result = workflow.discover(s, scheduled=True, sector="Private")
    assert not result["errors"] and result["count"] == 1
    preparation.batch(Event())
    # Nearby dates alone cannot turn a generic excerpt into draft evidence.
    assert generated == ([LONG, LONG] if excerpt == INTRO else [])


def test_one_donor_cannot_overwrite_two_matching_openings():
    with Session.begin() as db:
        first, second = seed(db, posting(), posting(requisition="456"))
        donor = posting("Ashby").model_dump()
        result = enrichment.enrich(db, [donor])
        assert result["review"] == 2 and result["updated"] == 0
        assert first.body["description"] == second.body["description"] == INTRO


def test_no_match_for_remote_boilerplate_or_stale_opening():
    from datetime import date, timedelta

    with Session.begin() as db:
        (row,) = seed(
            db,
            posting(
                location="Remote",
                description=INTRO
                + " We need an expert who can automate server provisioning and deployment.",
            ),
        )
        donor = posting("Ashby", location="Remote").model_dump()
        assert enrichment.enrich(db, [donor])["review"] == 1
        row.body = dict(row.body, description=INTRO, posted=str(date.today()))
        assert (
            enrichment.enrich(db, [dict(donor, posted=str(date.today() - timedelta(days=90)))])[
                "review"
            ]
            == 1
        )
        assert row.body["description"] == INTRO


@pytest.mark.parametrize("mode", ["Semi-autonomous", "Advanced assisted"])
def test_partial_adzuna_skips_scheduled_drafts(monkeypatch, mode):
    # Even a perfect excerpt score must leave the job discoverable without
    # creating documents or an in-app Ready for review notice.
    with Session.begin() as db:
        workflow.add(db, "profile", {"verified": True, "skills": "Linux"})
    settings = Settings(boards="", Adzuna=True, scheduleApis=True, autonomy=mode).model_dump()
    monkeypatch.setattr(workflow, "private_search", lambda *a, **kw: ([posting()], 1, False))
    with Session.begin() as db:
        workflow.add(db, "settings", settings)
    monkeypatch.setattr(
        preparation, "match", lambda *a: dict(score=100, recommendation="Apply", nearby=True)
    )
    monkeypatch.setattr(
        preparation, "compose", lambda *a: pytest.fail("Unexpected scheduled draft")
    )
    result = workflow.discover(settings, scheduled=True, sector="Private")
    preparation.batch(Event())
    assert result["count"] == 1 and not result["errors"]
    with Session() as db:
        job = rows(db, "job").first().body
        assert job["status"] == "Discovered" and not job["drafts"]
        assert not rows(db, "revision").first()


def test_title_location_variants_and_review():
    from server.description_queue import review_groups

    with Session.begin() as db:
        (row,) = seed(
            db, posting(title="Sr. Cyber Security Engineer - Hybrid", location="Manhattan, NY")
        )
        donor = posting(
            "Lever", title="Senior Cybersecurity Engineer", location="New York, New York"
        ).model_dump()
        assert (
            enrichment.enrich(
                db,
                [
                    dict(
                        donor,
                        description=LONG.replace(
                            INTRO,
                            "Additional expectations include detailed audit reporting and documentation of technical milestones.",
                        ),
                    )
                ],
            )["review"]
            == 1
        )
        assert review_groups(db)[0]["options"][0]["url"] == donor["url"]
        assert enrichment.enrich(db, [donor])["updated"] == 1
        assert row.body["description"] == LONG


def test_startup_reuses_saved_jsearch_without_credits():
    from server import description_queue as queue

    with Session.begin() as db:
        seed(db, posting(title="IT Tech Support"), posting("JSearch", title="IT Technical Support"))
        queue.control(db, "local")
    assert queue.startup_compare()
    with Session.begin() as db:
        assert not next(queue.jobs(db)).body.get("fullDescription")
        queue.control(db, "local")
    assert queue.startup_compare()
    with Session() as db:
        assert next(queue.jobs(db)).body["description"] == LONG
        assert not list(rows(db, "usage_JSearch"))
        assert queue.summary(db)["checked"] == 0
