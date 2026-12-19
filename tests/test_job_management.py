# Compare missing-field review with a full refresh. Reset should preserve protected work and
# provider usage.
import pytest
from fastapi.testclient import TestClient

from server.db import Session, add, latest, rows
from server.jobs import Job, ingest
from server.main import app
from server.workflow import search_lock

BASE = "/api/job-management/"


@pytest.fixture
def client():
    with TestClient(app, base_url="http://localhost:3000") as c:
        c.get("/")
        c.headers["X-JobForge"] = "1"
        yield c


def test_missing_all_and_corrections(client):
    client.post("/api/profile", json={"name": "Test", "verified": True, "skills": "Linux"})
    with Session.begin() as db:
        job = Job(
            title="IT Specialist",
            company="Example",
            source="USAJOBS",
            description="Linux required. Must have 5 years of experience. Travel up to 50%.",
            travel="Occasional travel",
        )
        row, _ = ingest(db, job, [])
        row.body = dict(
            row.body,
            skills="COBOL",
            experience="N/A",
            level="N/A",
            category="Stale",
            drafts={"Resume": {"text": "Keep"}},
            notes="Keep",
            saved=True,
        )

    def current():
        return client.get("/api/state").json()["jobs"][0]

    before = current()
    hints = {
        "category": {"IT Operations": [row.id]},
        "level": {"Mid-level": [row.id]},
        "travel": {"50%": [row.id]},
    }

    def review(mode):
        return client.post(BASE + "review", json=dict(mode=mode, suggestions=hints)).json()

    assert review("missing")["changed"] == 1
    j = current()
    assert j["level"] == "Mid-level" and "5 years" in j["experience"]
    assert j["category"] == "Stale" and j["skills"] == "COBOL"
    assert review("all")["changed"] == 1
    j = current()
    assert j["category"] == "IT Operations" and j["skills"] == "Linux"
    assert j["travel"] == "Occasional travel" and j["report"] != before["report"]
    assert all(j[k] == before[k] for k in ("drafts", "notes", "saved", "stamp", "id"))
    edit = {k: j[k] for k in Job.model_fields}
    edit.update(level="Junior", category="N/A", skills="Personal edit")
    assert client.post(f"/api/jobs/{row.id}/correct", json=edit).is_success
    for mode in ("all", "missing"):
        assert review(mode)["changed"] == 0
        assert all(current()[k] == edit[k] for k in ("level", "category", "skills"))


def test_reset_protects_work_and_usage(client):
    with Session.begin() as db:

        def feed(name, **values):
            row, _ = ingest(
                db, Job(company=name, title="IT", source="JSearch · Indeed", requisition=name), []
            )
            row.body = dict(row.body, **values)
            return row

        for k, value in dict(
            saved=True,
            status="Applied",
            notes="Note",
            applied="2026-01-01",
            followup="2026-02-02",
            history=[{"status": "Preparing"}],
            answers=["A"],
            drafts={"Resume": {"text": "Kept"}},
            original={"title": "Old"},
        ).items():
            feed(k, **{k: value})
        for kind in ("revision", "answer"):
            add(db, kind, {"job": feed(kind).id})
        ingest(
            db,
            Job(
                title="IT",
                company="Manual",
                url="https://boards.greenhouse.io/test",
                requisition="JOB01",
            ),
        )
        feed("Discard")
        legacy = feed("Old")
        legacy.body = {
            k: v for k, v in legacy.body.items() if k not in ("manualEntry", "sourceFields")
        }
        for kind in (
            "usage_JSearch",
            "usage_Adzuna",
            "profile",
            "file",
            "settings",
            "pair",
            "run",
            "search_test",
            "search_test_today",
        ):
            add(db, kind, {"test": True})
    preview = client.post(BASE + "preview").json()
    assert preview["remove"] == 2 and preview["kept"] == 12
    payload = {"token": preview["token"]}
    assert client.post(BASE + "reset", json=payload).status_code == 422
    with Session.begin() as db:
        assert len(list(rows(db, "job"))) == 14
        feed("New")
    payload["confirm"] = "RESET"
    assert client.post(BASE + "reset", json=payload).status_code == 409
    payload["token"] = client.post(BASE + "preview").json()["token"]
    with search_lock:
        assert client.post(BASE + "reset", json=payload).status_code == 409
    assert client.post(BASE + "reset", json=payload).json()["removed"] == 3
    with Session() as db:
        assert len(list(rows(db, "job"))) == 12
        for kind in ("usage_JSearch", "usage_Adzuna", "profile", "file", "settings", "pair", "run"):
            assert latest(db, kind) == {"test": True}
        assert not latest(db, "search_test") and not latest(db, "search_test_today")
        assert latest(db, "activity")["message"].startswith("Reset search progress")


def test_delete_firefox_listing(client):
    # Exercise the actual importer and simulate a draft arriving during confirmation.
    auth = {"Authorization": "Bearer " + client.post("/api/pair").json()}
    id = client.post(
        "/api/ext/import",
        headers=auth,
        json={"title": "IT Support", "company": "Example", "description": "Original"},
    ).json()
    path = f"/api/jobs/{id}/delete"
    preview = client.post(path + "-preview").json()
    assert client.post(path, json=preview).status_code == 422
    with Session.begin() as db:
        add(db, "revision", {"job": id, "kind": "Resume"})
        add(db, "answer", {"job": id, "question": "Specific"})
        add(db, "answer", {"job": None, "question": "Shared"})
        other, _ = ingest(db, Job(title="Other", company="Example", description="Another"), [])
        add(db, "revision", {"job": other.id, "kind": "Resume"})
    assert client.post(path, json=dict(confirm="DELETE", token=preview["token"])).status_code == 409
    preview = client.post(path + "-preview").json()
    assert preview["revisions"] == preview["answers"] == 1
    assert client.post(path, json=dict(confirm="DELETE", token=preview["token"])).json() == {
        "deleted": id
    }
    assert client.post(path + "-preview").status_code == 404
    with Session.begin() as db:
        assert [r.id for r in rows(db, "job")] == [other.id]
        assert [r.body["job"] for r in rows(db, "revision")] == [other.id]
        assert [r.body["question"] for r in rows(db, "answer")] == ["Shared"]
