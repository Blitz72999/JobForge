# Check normalization and matching with realistic provider shapes, including structured fields
# returned by USAJOBS.
import pytest

from server.feeds import normalize
from server.jobs import Job, Settings, in_scope, match, nearby, same


def test_job():
    j = Job(
        company="Example",
        title="SOC Analyst",
        location="Peekskill, NY",
        description="Salary $60,000. Required Python. Preferred Linux.",
        url="https://boards.greenhouse.io/test",
    ).model_dump()
    assert j["skills"] and j["source"] == "Greenhouse" and j["salary"] == "$60,000"
    s = Settings().model_dump()
    assert same(j, dict(j, url="https://example.com", source="LinkedIn")) and in_scope(j, s)
    assert nearby(dict(j, location="White Plains, NY"), s)
    assert not nearby(dict(j, location="Boston, MA"), s)
    assert match(dict(j, skills="Python"), {"skills": "Python"}, s)["recommendation"] == "Apply"
    assert match(j, {}, s) is None
    with pytest.raises(ValueError):
        Job(title="A", company="B", url="javascript:alert(1)")


def test_feed():
    jobs = normalize(
        "Greenhouse",
        "sample",
        {
            "jobs": [
                dict(
                    title="IT",
                    absolute_url="https://example.com",
                    content="<p>Linux</p>",
                    location={"name": "Remote"},
                )
            ]
        },
    )
    assert jobs[0].skills == "Linux"


def test_public_query(monkeypatch):
    import httpx

    from server import feeds

    def fake(url, **kwargs):
        req = httpx.Request("GET", url, params=kwargs["params"])
        assert req.url.params["content"] == "true"
        return httpx.Response(200, request=req, json={"jobs": []})

    monkeypatch.setattr(feeds.httpx, "get", fake)
    assert feeds.fetch("Greenhouse test") == []
    with pytest.raises(ValueError):
        feeds.fetch("Greenhouse ../../private")


def test_usajobs_fields(monkeypatch):
    import httpx

    from server import feeds

    def fake(url, **kwargs):
        assert kwargs["params"]["JobCategoryCode"] == "2210"
        desc = dict(
            PositionTitle="IT Specialist",
            OrganizationName="Agency",
            PositionURI="https://example.org/test",
            PositionLocationDisplay="Boston, MA",
            PositionID="TEST",
            JobCategory=[{"Code": "2210"}],
            JobGrade=[{"Code": "GS"}],
            PositionSchedule=[{"Name": "Full-time"}],
            PositionOfferingType=[{"Name": "Permanent"}],
            PositionRemuneration=[
                {"MinimumRange": "75000", "MaximumRange": "112000", "Description": "Per Year"}
            ],
            PublicationStartDate="2026-01-01",
            ApplicationCloseDate="2026-03-01",
            QualificationSummary="<p>Required Linux</p>",
            UserArea={
                "Details": {
                    "LowGrade": "09",
                    "HighGrade": "11",
                    "TeleworkEligible": True,
                    "TravelRequirement": [{"Name": "25% or less"}],
                    "Relocation": False,
                }
            },
        )
        return httpx.Response(
            200,
            request=httpx.Request("GET", url),
            json={"SearchResult": {"SearchResultItems": [{"MatchedObjectDescriptor": desc}]}},
        )

    monkeypatch.setattr(feeds.httpx, "get", fake)
    monkeypatch.setattr(feeds.keyring, "get_password", lambda *_: "fixture")
    post = feeds.fetch("USAJOBS 2210")[0]
    assert (post.grade, post.series, post.travel, post.schedule, post.appointment) == (
        "GS-09–GS-11",
        "2210",
        "25% or less",
        "Full-time",
        "Permanent",
    )
    assert post.telework == "Yes" and post.relocation == "No" and post.skills == "Linux"
