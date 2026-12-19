# Synthetic source responses and resume evidence cover the scoring and
# recommendation boundaries without contacting any provider.
import json
from contextlib import contextmanager
from types import SimpleNamespace

from server import employer_pages, federal, preparation, workflow
from server.aggregators import convert
from server.db import Session
from server.jobs import Job, Settings, ingest, match, nearby


def posting(**changes):
    return Job(
        **dict(
            {"title": "IT Specialist", "company": "Example", "location": "Peekskill, NY"}, **changes
        )
    ).model_dump()


def test_recommendation_area_and_unattended_drafts():
    prefs = Settings(
        autonomy="Semi-autonomous", threshold=0, extras="Boston", base="10566", radius=35
    ).model_dump()
    assert nearby(posting(location="White Plains, New York, United States"), prefs)
    assert nearby(posting(location="Boston, MA"), prefs)
    assert nearby(posting(location="Albany, NY; Peekskill, NY"), prefs)
    assert not nearby(posting(location="Albany, NY", mode="Hybrid"), prefs)
    assert not nearby(posting(location="Unknown"), prefs)
    assert not nearby(posting(location="MD"), prefs)
    assert not nearby(posting(location="Remote", mode="Remote"), dict(prefs, remote=False))
    assert not nearby(posting(mode="Remote", description="Remote work is not available."), prefs)
    profile = {"verified": True, "skills": "Linux"}
    with Session.begin() as db:
        j = Job(title="IT Support", location="Seattle, WA", company="Fixture", skills="Linux")
        row, _ = ingest(db, j, [])
        assert preparation.score(row, profile, prefs, False) is None
        row.body = dict(row.body, mode="Remote")
        assert preparation.score(row, profile, prefs, False) == 100


def test_critical_specialty_not_optional_or_generic():
    prefs = Settings(threshold=0).model_dump()
    profile = {"skills": "Linux, DNS, SQL", "projects": "Learning COBOL."}
    job = posting(title="COBOL Developer", skills="Linux, DNS, SQL", salary="$140000")
    result = match(job, profile, prefs)
    assert result["score"] <= 25 and result["criticalGaps"] == ["COBOL"]
    assert result["recommendation"] == "Skip" and "COBOL" in result["skillGaps"]
    supported = match(job, dict(profile, experience="Maintained COBOL programs."), prefs)
    assert not supported["criticalGaps"] and supported["score"] > 25
    alt = dict(
        job,
        title="Application Developer",
        required="Python or COBOL required.",
        preferred="COBOL preferred.",
    )
    assert not match(alt, profile, prefs)["criticalGaps"]
    assert match(dict(alt, required="COBOL is required."), profile, prefs)["criticalGaps"] == [
        "COBOL"
    ]


def test_competency_evidence_and_missing_component():
    job = posting(
        sector="Federal",
        specialized="Ability to communicate orally and in writing.\nSkill installing, configuring and supporting various systems.",
    )
    p = {
        "experience": "Trained new staff.\nDocumented technical issues.\nInstalled Windows and configured servers.\nSupported laptops."
    }
    s = Settings().model_dump()
    result = match(job, p, s)
    assert result["scores"]["Required"] >= 80 and not result["missing"]
    assert len(result["evidenceLinks"]) == 5
    assert all(x["strength"] == "Strong overlap" for x in federal.matrix(job, p))
    incomplete = {"experience": "Trained staff.\nNo experience installing or configuring systems."}
    partial = match(job, incomplete, s)
    assert partial["scores"]["Required"] < 50 and len(partial["missing"]) == 2
    assert "Documented technical issues" in federal.matrix(job, p)[0]["evidence"]
    assert not match(job, {"skills": "Windows, Linux"}, s)["evidenceLinks"]


def test_jsearch_routing_and_longer_descriptions():
    item = dict(
        job_title="IT Specialist",
        employer_name="Fixture",
        job_id="abc",
        job_publisher="USAJobs",
        job_apply_link="https://example.org/post",
        job_description="Support the department.",
    )
    job = convert("JSearch", item)
    assert job.sector == "Federal" and job.source == "JSearch · USAJobs"
    other = dict(item, job_publisher="Indeed", job_apply_link="https://usajobs.gov.example.org/job")
    assert convert("JSearch", other).sector == "Private"
    assert (
        convert(
            "JSearch", dict(other, apply_options=[{"apply_link": "https://www.usajobs.gov/job/23"}])
        ).sector
        == "Federal"
    )
    newer = convert(
        "JSearch",
        dict(
            item,
            job_highlights={
                "Responsibilities": ["Support the department.", "Resolve tickets."],
                "Qualifications": ["Linux required."],
                "Benefits": ["Paid vacation"],
            },
        ),
    )
    assert (
        newer.description.count("Support the department.") == 1
        and "Resolve tickets." in newer.description
    )
    with Session.begin() as db:
        row, _ = ingest(db, job, [])
        workflow.repair_description(row, newer)
        assert "Linux" in row.body["skills"] and "Paid vacation" in row.body["description"]
        row.body = dict(
            row.body, description="Support the department.", manualFields=["description"]
        )
        workflow.repair_description(row, newer)
        assert row.body["description"] == "Support the department."


def test_schema_extracts_extra_sections():
    job = {
        "@type": "JobPosting",
        "title": "Support",
        "hiringOrganization": {"name": "Acme"},
        "description": "Intro",
        "responsibilities": ["Handle tickets."],
        "qualifications": "<p>IT experience</p>",
        "skills": "Linux",
    }
    html = '<script type="application/ld+json">' + json.dumps(job) + "</script>"
    html += """<main><div itemprop="description">Intro</div><h3>Desired Skills :</h3>
      <ul><li>Problem solving</li></ul><form>Private details</form></main>"""
    body = employer_pages.extract("acme", html)["description"]
    assert "Problem solving" in body and "Private details" not in body
    assert all(x in body for x in ("Intro", "Handle tickets.", "IT experience", "Linux"))


def test_ashby_limit_is_per_board(monkeypatch):
    @contextmanager
    def stream(method, url, **kwargs):
        size = 16000001 if "large" in url else 5000001
        yield SimpleNamespace(raise_for_status=lambda: None, iter_bytes=lambda: [b"x" * size])

    monkeypatch.setattr(employer_pages.httpx, "stream", stream)
    pages = employer_pages.PublicPages(lambda _: False)
    import pytest

    with pytest.raises(ValueError, match="16 MB"):
        pages.read("api.ashbyhq.com", "/posting-api/job-board/large")
    assert not pages.blocked
    assert len(pages.read("api.ashbyhq.com", "/posting-api/job-board/small")) == 5000001
