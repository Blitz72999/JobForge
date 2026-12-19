# Exercise the desktop queue against disposable records, including restarts,
# simultaneous edits, and the distinction between manual and automatic limits.
from threading import Event

import pytest
from fastapi import HTTPException

from server import preparation as q
from server import workflow
from server.db import Record, Session, add, rows
from server.jobs import Job, Settings, ingest
from server.profile import Profile


@pytest.fixture(autouse=True)
def ready(monkeypatch):
    q.wake.clear()
    with Session.begin() as db:
        add(
            db,
            "settings",
            Settings(
                autonomy="Semi-autonomous",
                prepareLimit=1,
                prepareMode="Conservative",
                base="Newark, NJ",
                extras="Boston",
            ).model_dump(),
        )
        add(db, "profile", Profile(name="Example", verified=True, skills="Linux").model_dump())
    yield
    q.wake.clear()


def seed(db, company="Fixture", **kwargs):
    j = Job(
        **dict(
            {
                "title": "IT Administrator",
                "location": "Newark, NJ",
                "company": company,
                "skills": "Linux",
            },
            **kwargs,
        )
    )
    return ingest(db, j, [])[0]


def test_budget_mode_missing_only_and_manual_override(monkeypatch):
    notices = []
    monkeypatch.setattr(q.desktop, "notify_ready", lambda s, fed: notices.append(fed))
    with Session.begin() as db:
        a = seed(db)
        a.body = dict(a.body, drafts={"Resume": {"text": "Keep this", "approved": True}})
        b = seed(db, "Agency", sector="Federal")
    q.batch(Event())
    q.batch(Event())
    with Session.begin() as db:
        assert (
            q.status(db)["automatic"] == q.status(db)["completed"] == q.status(db)["pending"] == 1
        )
        ready, other = sorted(rows(db, "job"), key=lambda r: r.body["status"] != "Ready for review")
        assert len(ready.body["drafts"]) == 2
        assert q.enqueue(db, q.Selection(ids=[a.id, b.id, b.id]))["count"] == 1
        assert other.body["prepareRequested"]
    q.batch(Event())
    with Session() as db:
        assert q.status(db)["automatic"] == 1 and q.status(db)["completed"] == 2
        assert db.get(Record, a.id).body["drafts"]["Resume"] == {
            "text": "Keep this",
            "approved": True,
        }
        drafts = db.get(Record, b.id).body["drafts"]
        assert drafts["Federal resume"]["mode"] == "Conservative"
        assert drafts["Cover letter"]["tone"] == "Formal federal"
        assert len(list(rows(db, "revision"))) == 3
        assert sorted(notices) == [False, True]


def test_manual_refresh_and_late_enrichment(monkeypatch):
    with Session.begin() as db:
        s = workflow.settings(db)
        s.update(boards="Lever example", autonomy="Assisted")
        add(db, "settings", s)
    monkeypatch.setattr(
        workflow,
        "fetch",
        lambda *a: [
            Job(
                title="IT Administrator",
                location="Boston, MA",
                company="Example",
                source="Adzuna",
                skills="Linux",
            )
        ],
    )
    assert workflow.discover(s, sector="Private")["count"] == 1
    with Session.begin() as db:
        row = rows(db, "job").first()
        with pytest.raises(HTTPException):
            q.enqueue(db, q.Selection(ids=[row.id]))
        row.body = dict(row.body, fullDescription=True, description="Linux required.")
    q.batch(Event())
    with Session.begin() as db:
        assert not rows(db, "revision").first()
        add(db, "settings", dict(s, autonomy="Advanced assisted"))
    q.batch(Event())
    with Session() as db:
        assert rows(db, "job").first().body["status"] == "Ready for review"


def test_ineligible_and_deletion_hold():
    with Session.begin() as db:
        for i, change in enumerate(
            [
                dict(applied="y"),
                dict(status="Archived"),
                dict(status="Interviewing"),
                dict(holdAutomaticDrafts=True),
                dict(source="Adzuna"),
                dict(delistedOn="2025-01-01"),
                dict(country="CA"),
                dict(description="Must hold an active secret clearance."),
                dict(skills="Python"),
            ]
        ):
            r = seed(db, str(i))
            r.body = dict(r.body, **change)
        assert not q.candidates(db)


def test_stale_input_and_failed_second_document(monkeypatch):
    with Session.begin() as db:
        row = seed(db)

    def compose(p, j, s, opt):
        if opt.kind == "Resume":
            return dict(kind="Resume", approved=False, text="temporary")
        raise ValueError("private error")

    monkeypatch.setattr(q, "compose", compose)
    q.batch(Event())
    with Session.begin() as db:
        assert not rows(db, "revision").first()
        assert not q.candidates(db)
        assert q.status(db)["failed"] == 1 and q.status(db)["automatic"] == 0
        q.enqueue(db, q.Selection(ids=[row.id]))

    def concurrent(p, j, s, opt):
        with Session.begin() as db:
            workflow.change(db, db.get(Record, row.id), status="Archived")
        return dict(kind=opt.kind, approved=False, text="stale")

    monkeypatch.setattr(q, "compose", concurrent)
    q.batch(Event())
    q.batch(Event())
    with Session() as db:
        assert not rows(db, "revision").first()
        assert not db.get(Record, row.id).body["prepareRequested"]


def test_verified_and_threshold_changes(monkeypatch):
    with Session.begin() as db:
        seed(db)
        add(db, "profile", Profile(name="Example", skills="Linux", verified=False).model_dump())
        assert not q.candidates(db)
        add(db, "profile", Profile(name="Example", skills="Linux", verified=True).model_dump())
        monkeypatch.setattr(
            q, "match", lambda *a: dict(score=60, recommendation="Review", nearby=True)
        )
        assert not q.candidates(db)
        add(db, "settings", dict(workflow.settings(db), threshold=60))
        assert len(q.candidates(db)) == 1
        add(db, "settings", dict(workflow.settings(db), autoPrepare=False))
        assert not q.candidates(db)


def test_desktop_worker_and_on_demand_request():
    # Run the real lifespan worker, including polling, without a model or
    # external provider. A second request for a complete job must do nothing.
    import time

    from fastapi.testclient import TestClient

    from server.main import app

    with Session.begin() as db:
        add(db, "settings", dict(workflow.settings(db), autonomy="Manual", autoFeeds=False))
        job = seed(db)
    with TestClient(app, base_url="http://localhost:3000") as client:
        client.get("/")
        client.headers["X-JobForge"] = "1"
        url = "/api/preparation"
        response = client.post(url, json={"ids": [job.id]})
        assert response.json() == {"count": 1}
        for _ in range(60):
            if client.get(url).json()["completed"]:
                break
            time.sleep(0.1)
        assert client.get(url).json()["completed"] == 1
        assert client.get("/api/state").json()["jobs"][0]["status"] == "Ready for review"
        assert client.post(url, json={"ids": [job.id]}).status_code == 409


def test_rollover_and_notifications(monkeypatch):
    from types import SimpleNamespace

    messages = []
    monkeypatch.setattr(
        q.desktop,
        "_tray_icon",
        SimpleNamespace(visible=True, notify=lambda *args: messages.append(args)),
    )
    with Session.begin() as db:
        add(db, q.DAY, dict(date="2000-01-01", automatic=1, completed=1, failed=0))
        assert q.usage(db)["automatic"] == 0
        s = workflow.settings(db)
    q.desktop.notify_ready(dict(s, notifyPrivate=False), False)
    q.desktop.notify_ready(dict(s, jobNotifications=False), True)
    assert not messages
    q.desktop.notify_ready(s, True)
    assert len(messages) == 1
