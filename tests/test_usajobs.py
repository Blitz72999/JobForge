# Use a multi-page federal response to check full coverage, travel categories and recovery from
# a later page failure.
from collections import Counter

import httpx
import pytest

from server import feeds, workflow
from server.db import Session, rows
from server.jobs import IT_SERIES, Settings


def item(i, **details):
    return dict(
        MatchedObjectId=str(i),
        MatchedObjectDescriptor=dict(
            PositionTitle="IT Specialist",
            OrganizationName="Agency",
            PositionID=f"REF{i}",
            PositionURI=f"https://example.org/{i}",
            PositionLocationDisplay="Multiple locations",
            PositionLocation=[dict(CountryCode="United States")],
            JobCategory=[dict(Code="2200"), dict(Code="2210")],
            UserArea=dict(Details=details),
            PublicationStartDate="2026-01-01",
            ApplicationCloseDate="2030-01-01",
        ),
    )


@pytest.fixture
def api(monkeypatch):
    monkeypatch.setattr(feeds.keyring, "get_password", lambda *_: "test")

    def install(handler):
        def get(url, params, **kwargs):
            return httpx.Response(
                200, request=httpx.Request("GET", url), json={"SearchResult": handler(params)}
            )

        monkeypatch.setattr(feeds.httpx, "get", get)

    return install


def test_all_361_and_travel_counts(api):
    calls = []
    codes = [0] * 68 + [1] * 227 + [2] * 59 + [5] * 6 + [7]

    def page(p):
        assert p["Keyword"] == "network" and p["JobCategoryCode"] == "2210"
        start = (p["Page"] - 1) * p["ResultsPerPage"]
        calls.append(p["Page"])
        return dict(
            SearchResultCountAll=361,
            UserArea=dict(NumberOfPages="4"),
            SearchResultItems=[
                item(i, TravelCode=c) for i, c in enumerate(codes[start : start + 100], start)
            ],
        )

    api(page)
    s = Settings().model_dump()
    result = workflow.discover(s, keyword="network", sector="Federal", series="2210")
    assert result["count"] == 361 and not result["errors"] and calls == [1, 2, 3, 4]
    with Session() as db:
        stored = [r.body for r in rows(db, "job")]
    assert all(j["series"] == "2210" and j["country"] == "United States" for j in stored)
    tally = Counter(j["travel"] for j in stored)
    assert [tally[label] for label in feeds.TRAVEL.values()] == [68, 227, 59, 6, 1, 0]


def test_later_page_failure_and_repair(api):
    def page(p):
        if p["Page"] == 2:
            raise httpx.ReadTimeout("timeout")
        return dict(
            UserArea=dict(NumberOfPages="2"), SearchResultItems=[item(1, TravelPercentage="1")]
        )

    api(page)
    s = Settings().model_dump()
    result = workflow.discover(s, sector="Federal")
    assert result["count"] == 1 and "Incomplete search" in result["errors"][0]
    with Session.begin() as db:
        r = rows(db, "job").first()
        r.body = dict(r.body, series="2200", travel="", country="", notes="keep")
    api(
        lambda p: dict(
            SearchResultItems=[item(1, TravelRequirement=[{"Code": "1"}]), item(2, TravelCode=8)]
        )
    )
    result = workflow.discover(s, sector="Federal")
    assert result["count"] == 1 and not result["errors"]
    with Session() as db:
        a, b = [r.body for r in rows(db, "job")]
    assert a["travel"] == "76% or greater"
    assert (b["travel"], b["series"], b["country"], b["notes"]) == (
        "Occasional travel",
        "2210",
        "United States",
        "keep",
    )


def test_travel_missing_lookup(api):
    def response(p):
        if p["Fields"] == "Full":
            return dict(SearchResultItems=[item(1), item(2), item(3)])
        ids = {"5": ["1"], "0": ["2"]}.get(p["TravelPercentage"], [])
        return dict(SearchResultItems=[dict(MatchedObjectId=k) for k in ids])

    api(response)
    assert [j.travel for j in feeds.fetch("USAJOBS 2210")] == ["50% or less", "Not required", ""]


def test_repeated_page_is_reported(api):
    api(lambda p: dict(SearchResultItems=[item(1, TravelCode=7)], SearchResultCountAll=2))
    with pytest.raises(feeds.IncompleteSearch) as exc:
        feeds.fetch("USAJOBS 2210")
    assert len(exc.value.jobs) == 1


def test_series_menu_queries(monkeypatch):
    calls = []
    monkeypatch.setattr(workflow, "fetch", lambda line, keyword: calls.append(line) or [])
    s = Settings().model_dump()
    workflow.discover(s, sector="Federal")
    assert calls == ["USAJOBS 2210"]
    calls.clear()
    workflow.discover(s, sector="Federal", series="all")
    assert calls == ["USAJOBS " + k for k in IT_SERIES]


def test_code_only_categories_and_legacy_repair(api):
    # Simulate an older import where only agency notes or incidental text
    # survived. Refreshing the identical ID must retain application work.
    ad = item(900, TravelCode=0)
    desc = ad["MatchedObjectDescriptor"]
    desc["QualificationSummary"] = "PART-TIME experience counts. Contract administration required."
    api(lambda p: dict(SearchResultItems=[ad]))
    s = Settings().model_dump()
    assert workflow.discover(s, sector="Federal")["count"] == 1
    with Session.begin() as db:
        row = rows(db, "job").first()
        assert not row.body["schedule"] and not row.body["appointment"]
        row.body = dict(row.body, schedule="PART-TIME", appointment="N/A", notes="keep", saved=True)
    desc.update(
        PositionSchedule=[dict(Name="Flex time available", Code="1")],
        PositionOfferingType=[dict(Name=None, Code=15317)],
    )
    assert workflow.discover(s, sector="Federal")["count"] == 0
    with Session.begin() as db:
        row = rows(db, "job").first()
        assert row.body["schedule"] == row.body["employment"] == "Full-time"
        assert row.body["appointment"] == "Permanent"
        assert {"schedule", "appointment"} <= set(row.body["sourceFields"])
        assert row.body["notes"] == "keep" and row.body["saved"]
        row.body = dict(
            row.body,
            manualFields=["appointment", "schedule"],
            appointment="",
            schedule="Intermittent",
        )
    workflow.discover(s, sector="Federal")
    with Session() as db:
        record = rows(db, "job").first().body
        assert record["appointment"] == "" and record["schedule"] == "Intermittent"


def test_alternate_schedule_and_appointment_shapes():
    raw = item(99, PositionScheduleTypeCode=[2, 4], PositionOfferingTypeCode="15317")
    raw["MatchedObjectDescriptor"].update(
        PositionSchedule=None, PositionOfferingType=[None, {"Name": ""}]
    )
    job = feeds.normalize("USAJOBS", "2210", [raw])[0]
    assert job.schedule == "Part-time, Intermittent" and job.appointment == "Permanent"
    raw = item(12)
    raw["MatchedObjectDescriptor"].update(
        PositionSchedule={"Code": "9999"},
        PositionOfferingType=None,
        QualificationSummary="Work schedule: Shift work. Appointment type: Term.",
    )
    job = feeds.normalize("USAJOBS", "2210", [raw])[0]
    assert job.schedule == "Shift work" and job.appointment.lower() == "term"


def test_full_announcement_backfills_saved_job(api):
    # Older versions kept only summary and qualifications. New administrative
    # instructions should survive sparse responses without influencing skills.
    ad = item(798, TravelCode=0, JobSummary="Maintain systems")
    descriptor = ad["MatchedObjectDescriptor"]
    descriptor["QualificationSummary"] = "Experience with Linux"
    api(lambda p: dict(SearchResultItems=[ad]))
    s = Settings().model_dump()
    workflow.discover(s, sector="Federal")
    with Session.begin() as db:
        row = rows(db, "job").first()
        row.body = dict(
            row.body,
            description="Maintain systems",
            notes="my notes",
            manualFields=["education"],
            education="user edit",
        )
    details = descriptor["UserArea"]["Details"]
    details.update(
        MajorDuties=["<b>Manage</b> firewalls", "Support DNS"],
        Requirements="Must be a citizen.",
        ConditionsOfEmployment=["Background check"],
        Education="Degree accepted",
        Evaluations="<p>Technical interview</p>",
        RequiredDocuments=["Resume", "SF-50"],
        HowToApply='Email your resume to <a href="mailto:jobs@example.org?subject=ref">our office</a>. Include REF798.',
    )
    assert workflow.discover(s, sector="Federal")["count"] == 0
    with Session() as db:
        j = rows(db, "job").first().body
        for text in (
            "Manage firewalls",
            "Support DNS",
            "Must be a citizen.",
            "Background check",
            "Experience with Linux",
            "Technical interview",
        ):
            assert text in j["description"]
        assert j["education"] == "user edit" and j["notes"] == "my notes"
        assert "DNS" in j["skills"] and "SF-50" not in j["description"]
        assert j["documents"] == "Resume\nSF-50" and j["assessment"] == "Technical interview"
        assert "jobs@example.org" in j["howToApply"] and "REF798" in j["howToApply"]
        assert "jobs@example.org" not in j["description"]
    details.clear()
    details.update(JobSummary="New summary", TravelCode=0)
    workflow.discover(s, sector="Federal")
    with Session() as db:
        j = rows(db, "job").first().body
        assert "New summary" in j["description"] and "Support DNS" in j["description"]
        assert "jobs@example.org" in j["howToApply"]
