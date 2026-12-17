# Use controlled dates and board snapshots to check disappearance, return, expiration and
# protection during cleanup.
from datetime import date, timedelta

import pytest
from fastapi.testclient import TestClient

from server import expiration, workflow
from server.db import Session, add, latest, rows
from server.feeds import BoardJobs, IncompleteSearch
from server.jobs import Job, Settings, ingest
from server.main import app


def ago(n):
    return (date.today() - timedelta(days=n)).isoformat()


def status(**j):
    return expiration.availability(j, ago(2) + "T12:00:00", Settings().model_dump())


def test_expiry_calendar_and_confirmations():
    for days, label, due in (
        (30, "Active", False),
        (31, "Possibly expired", False),
        (60, "Possibly expired", False),
        (61, "Expired (estimated)", True),
    ):
        info = status(posted=ago(days))
        assert (info["label"], info["due"]) == (label, due)
    assert status(deadline=ago(0), posted=ago(91))["label"] == "Active"
    assert status(deadline=ago(1))["label"] == "Expired"
    assert not status(deadline=ago(29))["due"]
    assert status(deadline=ago(30))["due"]
    assert not status(deadline=ago(30), sourceFields=["title"])["due"]
    assert status(posted="invalid")["label"] == "Active"
    assert status(posted=ago(99), source="Lever", requisition="1")["label"] == "Active"
    assert status(posted=ago(99), boardSeen=ago(2))["label"] == "Active"
    assert expiration.availability(
        {"posted": ago(10)}, None, {"possibleDays": 4, "retentionDays": 5}
    )["due"]


@pytest.mark.parametrize("source", sorted(expiration.BOARDS))
def test_board_disappearance_and_return(monkeypatch, source):
    line = source + " example"
    s = Settings(boards=line).model_dump()
    job = Job(
        title="IT Specialist", company="Example", source=source, requisition="abc", posted=ago(99)
    )
    monkeypatch.setattr(workflow, "smart_details", lambda slug, jobs, known: (jobs, 0))

    def refresh(response, board=line):
        def fetch(*args):
            if isinstance(response, Exception):
                raise response
            return response

        monkeypatch.setattr(workflow, "fetch", fetch)
        workflow.discover(dict(s, boards=board))
        with Session() as db:
            (row,) = list(rows(db, "job"))
            return expiration.availability(row.body, row.stamp, s)["label"]

    assert refresh([job]) == "Active"
    assert refresh([], source + " unrelated") == "Active"
    assert refresh(BoardJobs([], [{}])) == "Active"
    assert refresh([]) == "Possibly expired"
    assert refresh(IncompleteSearch([], "partial")) == "Possibly expired"
    assert refresh(ValueError("offline")) == "Possibly expired"
    assert refresh([]) == "Expired"
    assert refresh(BoardJobs([], [{"id": "abc"}])) == "Active"


def test_expired_preview_and_automatic_cleanup():
    url = "/api/job-management/cleanup"
    with TestClient(app, base_url="http://localhost:3000") as client:
        client.get("/")
        client.headers["X-JobForge"] = "1"
        assert client.post("/api/settings", json={"autoCleanup": False}).is_success

        def feed(name, **values):
            row, _ = ingest(
                db,
                Job(
                    company=name,
                    title="IT",
                    source="JSearch · Indeed",
                    requisition=name,
                    posted=ago(80),
                ),
                [],
            )
            row.body = dict(row.body, **values)
            return row

        with Session.begin() as db:
            for k, v in dict(
                saved=True,
                notes="keep",
                status="Applied",
                drafts={"Resume": {"text": "keep"}},
                manualEntry=True,
                manualFields=["skills"],
            ).items():
                feed(k, **{k: v})
            for kind in ("answer", "revision"):
                add(db, kind, {"job": feed(kind).id})
            feed("old")
            feed("active", posted=ago(1))
            add(db, "search_test", {"page": 3})
            add(db, "usage_JSearch", {"credits": 5})
        assert workflow.daily_cleanup()
        plan = client.post(url).json()
        assert plan["remove"] == 1 and plan["protected"] == 8
        with Session.begin() as db:
            feed("extra")
        assert (
            client.post(url, json={"token": plan["token"], "confirm": "CLEAN"}).status_code == 409
        )
        confirm = {"token": client.post(url).json()["token"], "confirm": "CLEAN"}
        assert client.post(url, json=confirm).json()["removed"] == 2
        with Session.begin() as db:
            add(db, "settings", dict(autoFeeds=False, autoCleanup=True))
            feed("automatic")
        assert workflow.daily_cleanup()
        with Session() as db:
            assert len(list(rows(db, "job"))) == 9
            assert latest(db, "search_test") == {"page": 3}
            assert latest(db, "usage_JSearch") == {"credits": 5}
