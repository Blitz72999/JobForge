# Verify the desktop receives one summary per import and respects category preferences even if
# settings change during the run.
"""Search summaries use an in-process stand-in for the Windows notification area."""

from unittest.mock import Mock

import pytest

from server import desktop, workflow
from server.db import Session, add, rows
from server.jobs import Job, Settings


@pytest.fixture
def icon(monkeypatch):
    tray = Mock(visible=True)
    monkeypatch.setattr(desktop, "_tray_icon", tray)
    return tray


@pytest.mark.parametrize("scheduled", [True, False])
def test_one_summary_after_import(monkeypatch, icon, scheduled):
    private = Job(
        title="IT Administrator",
        company="Example",
        sector="Private",
        source="Greenhouse",
        requisition="1",
    )

    def feed(line, query):
        if line.startswith("USAJOBS"):
            return [
                Job(title="IT Specialist", company="Agency", source="USAJOBS", requisition=line)
            ]
        if line.startswith("Lever"):
            raise OSError("Offline")
        return [private, private, Job(title="Accountant", company="Another")]

    def committed(body, title):
        with Session() as db:
            assert len(list(rows(db, "job"))) == 3
        assert body == "Private 1   ·   Federal 2"
        assert title == "JobForge · 3 new jobs"

    monkeypatch.setattr(workflow, "fetch", feed)
    icon.notify.side_effect = committed
    s = Settings(boards="Greenhouse okta\nUSAJOBS 2210\nLever example\nUSAJOBS 1550").model_dump()
    result = workflow.discover(s, scheduled=scheduled)
    assert result["count"] == 3 and len(result["errors"]) == 1
    assert workflow.discover(s, scheduled=scheduled)["count"] == 0
    icon.notify.assert_called_once()


@pytest.mark.parametrize(
    ("options", "private", "federal", "expected"),
    [
        ({}, 0, 0, None),
        ({}, 1, 0, ("Private 1   ·   Federal 0", "JobForge · 1 new job")),
        ({"notifyPrivate": False}, 6, 1, ("Federal 1", "JobForge · 1 new job")),
        ({"notifyFederal": False}, 1234, 999, ("Private 1,234", "JobForge · 1,234 new jobs")),
        ({"notifyPrivate": False}, 3, 0, None),
        ({"notifyFederal": False}, 0, 3, None),
        ({"notifyPrivate": False, "notifyFederal": False}, 5, 6, None),
        ({"jobNotifications": False}, 5, 6, None),
    ],
)
def test_preferences(icon, options, private, federal, expected):
    desktop.notify_jobs(Settings(**options).model_dump(), private, federal)
    if expected:
        icon.notify.assert_called_once_with(*expected)
    else:
        icon.notify.assert_not_called()


def test_mute_during_search_and_legacy_settings(monkeypatch, icon):
    with Session.begin() as db:
        add(db, "settings", {"boards": "Greenhouse okta", "autoFeeds": True})
        s = workflow.settings(db)
    assert all(s[k] for k in ("jobNotifications", "notifyPrivate", "notifyFederal"))

    def feed(*args):
        with Session.begin() as db:
            add(db, "settings", dict(s, notifyPrivate=False))
        return [Job(title="Network Engineer", company="Example", sector="Private")]

    monkeypatch.setattr(workflow, "fetch", feed)
    assert workflow.discover(s, scheduled=True)["count"] == 1
    icon.notify.assert_not_called()


def test_tray_failure_does_not_fail_search(monkeypatch, icon):
    icon.notify.side_effect = OSError("Tray unavailable")
    s = Settings(boards="Greenhouse okta").model_dump()
    monkeypatch.setattr(
        workflow, "fetch", lambda *_: [Job(title="IT Specialist", company="Example")]
    )
    result = workflow.discover(s)
    assert not result["errors"] and result["count"] == 1
    icon.notify.assert_called_once()
    assert workflow.discover(s)["count"] == 0
    icon.notify.assert_called_once()


def test_tray_available_only_while_running(monkeypatch):
    s = Settings().model_dump()
    monkeypatch.setattr(desktop, "_tray_icon", None)
    icon = Mock(visible=True)
    icon.run.side_effect = lambda: desktop.notify_jobs(s, 1, 1)
    desktop.run_tray(icon)
    desktop.notify_jobs(s, 2, 3)
    icon.notify.assert_called_once_with("Private 1   ·   Federal 1", "JobForge · 2 new jobs")
