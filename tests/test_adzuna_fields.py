# Exercise short Adzuna excerpts and later full descriptions. Re-parsing should retain manual
# corrections and update the match.
from fastapi.testclient import TestClient

from server.aggregators import convert
from server.db import Session
from server.jobs import Job, ingest
from server.main import app


def ad(**overrides):
    data = dict(
        id=123,
        title="Senior Network Engineer – Linux / Azure (Remote)",
        company={"display_name": "Fixture"},
        location={"area": ["US", "Virginia", "Arlington"]},
        contract_time="full_time",
        contract_type="contract",
        created="2026-02-22T14:04:00Z",
        redirect_url="https://example.org/test",
        salary_is_predicted="0",
        salary_min=98000,
        salary_max=130000,
        description="We’re looking for an engineer to join our team.",
    )
    return convert("Adzuna", {**data, **overrides})


def test_uses_structured_terms_and_title():
    j = ad()
    assert (j.schedule, j.appointment, j.employment) == ("Full-time", "Contract", "Full-time")
    assert j.mode == "Remote" and "Linux" in j.skills and "Azure" in j.skills
    assert j.salary == "$98000 – $130000" and j.posted == "2026-02-22"
    assert j.country == "US" and j.location == "Arlington, Virginia"
    assert not j.experience and not j.required and not j.education
    j = ad(
        contract_time="part_time",
        contract_type="permanent",
        salary_is_predicted="1",
        title="IT Support – Hybrid",
        description="Must possess a degree. 5 years of experience. Travel up to 20%.",
    )
    assert j.appointment == "Permanent" and j.schedule == "Part-time" and j.mode == "Hybrid"
    assert j.required == j.education == "Must possess a degree."
    assert j.travel == "20%" and "5 years" in j.experience and not j.salary


def test_paste_replaces_excerpt_retains_corrections_and_recalculates():
    with TestClient(app, base_url="http://localhost:3000") as c:
        c.get("/")
        c.headers["X-JobForge"] = "1"
        c.post(
            "/api/profile", json={"name": "Test", "verified": True, "skills": "Linux, Azure"}
        ).raise_for_status()
        with Session.begin() as db:
            row, _ = ingest(db, ad(description="Python required."), [])
            row.body = dict(
                row.body, notes="Keep", drafts={"Resume": {"text": "My draft"}}, saved=True
            )

        def read():
            return c.get("/api/state").json()["jobs"][0]

        before = read()
        fields = {k: before[k] for k in Job.model_fields}
        path = f"/api/jobs/{row.id}"
        c.post(path + "/correct", json=dict(fields, travel="45%")).raise_for_status()
        assert c.post(path + "/description", json={"description": " "}).status_code == 422
        full = "Qualifications:\n• 5 years of experience\n• Linux and DNS\nPreferred skills:\n- Kubernetes\nBenefits:\nPension. Travel up to 20%."
        c.post(path + "/description", json={"description": full}).raise_for_status()
        j = read()
        assert j["description"] == full and j["original"]["description"] == "Python required."
        assert (
            j["required"] == "5 years of experience\nLinux and DNS"
            and j["preferred"] == "Kubernetes"
        )
        assert "Python" not in j["skills"] and "DNS" in j["skills"] and "Linux" in j["skills"]
        assert j["travel"] == "45%" and j["report"] != before["report"]
        assert all(
            j[k] == before[k]
            for k in (
                "notes",
                "drafts",
                "saved",
                "url",
                "schedule",
                "appointment",
                "id",
                "salary",
                "stamp",
            )
        )
        assert c.post(path + "/description", json={"description": full}).status_code == 422
        other = c.post("/api/jobs", json={"company": "Other", "title": "IT"}).json()
        assert (
            c.post(f"/api/jobs/{other}/description", json={"description": full}).status_code == 422
        )


def test_recheck_existing_combined_contract():
    with TestClient(app, base_url="http://localhost:3000") as c:
        c.get("/")
        c.headers["X-JobForge"] = "1"
        with Session.begin() as db:
            row, _ = ingest(db, ad(), [])
            old = {k: v for k, v in row.body.items() if k != "sourceFields"}
            row.body = dict(
                old,
                employment="full time permanent",
                schedule="full time permanent",
                skills="",
                appointment="",
                mode="",
            )
        assert c.post("/api/job-management/review", json={"mode": "all"}).json()["changed"] == 1
        j = c.get("/api/state").json()["jobs"][0]
        assert j["schedule"] == "Full-time" and j["appointment"] == "Permanent"
        assert "Linux" in j["skills"] and j["mode"] == "Remote"


def test_backfill_only_same_unedited_ad():
    from server.adzuna_fields import backfill

    with Session.begin() as db:
        row, _ = ingest(
            db, ad(location={}, salary_is_predicted=1, contract_time=None, contract_type=None), []
        )
        backfill(row, ad(id=999))
        assert not row.body["country"] and not row.body["salary"]
        backfill(row, ad())
        assert row.body["country"] == "US" and row.body["schedule"] == "Full-time"
        assert row.body["appointment"] == "Contract" and "salary" in row.body["sourceFields"]
        row.body = dict(row.body, original={"country": "US"}, country="")
        backfill(row, ad())
        assert not row.body["country"]
