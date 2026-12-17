# Track recent searches separately from the historical cursor and exercise the remaining budget
# after partial failures.
"""Simulated JSearch v2 calls. Never connect to a live provider."""

from datetime import date, timedelta

import httpx
import pytest

from server import aggregators, workflow
from server.db import Session
from server.jobs import Settings


def response(*ids, cursor=None):
    jobs = [
        dict(
            job_title="Network Engineer",
            employer_name=f"Test {i}",
            job_id=str(i),
            job_apply_link=f"https://example.org/{i}",
        )
        for i in ids
    ]
    return httpx.Response(200, json={"data": {"jobs": jobs, "cursor": cursor}})


@pytest.fixture
def client(monkeypatch):
    config = Settings(
        boards="", JSearch=True, JSearchDaily=100, JSearchPages=20, scheduleApis=True
    ).model_dump()
    calls = []
    queue = []

    def get(url, params, **kwargs):
        calls.append(
            (params.get("date_posted"), params.get("cursor"), params["num_pages"], params["query"])
        )
        return queue.pop(0)

    monkeypatch.setattr(aggregators.keyring, "get_password", lambda *_: "test-secret")
    monkeypatch.setattr(aggregators.httpx, "get", get)
    return config, calls, queue


@pytest.mark.parametrize(
    "count,expected", [(1, [5, 15]), (2, [5, 5, 10]), (3, [5, 5, 5, 5]), (4, [5] * 4)]
)
def test_batch_splits(client, count, expected):
    config, calls, queue = client
    for n in range(count):
        queue.append(response(n, cursor=f"recent-{n}" if n + 1 < count or count == 4 else None))
    if count < 4:
        queue.append(response(0, 20, cursor="history-secret"))
    r = workflow.discover(config)
    assert not r["errors"] and len(r["reports"]) == 1
    assert [x[2] for x in calls] == expected
    assert [x[:2] for x in calls[:count]] == [
        ("today", f"recent-{n - 1}" if n else None) for n in range(count)
    ]
    if count < 4:
        assert calls[-1][:2] == (None, None)
    assert r["count"] == count + int(count < 4)
    assert f"{len(calls)} requests" in r["reports"][0] and "secret" not in str(r)
    with Session() as db:
        assert aggregators.usage(db, "JSearch")["today"] == 20


def test_daily_restart_independent_of_history(client, monkeypatch):
    config, calls, queue = client
    queue.extend(
        [
            response(1),
            response(1, 2, cursor="next"),
            response(3, cursor="later"),
            response(4),
            response(5),
            response(6),
        ]
    )
    assert workflow.discover(config)["count"] == 2
    assert workflow.discover(config, scheduled=True)["count"] == 1
    assert calls[2][:3] == (None, "next", 20)

    class Tomorrow(date):
        @classmethod
        def today(cls):
            return date.today() + timedelta(days=1)

    monkeypatch.setattr(aggregators, "date", Tomorrow)
    assert workflow.discover(config)["count"] == 2
    assert [c[:3] for c in calls[3:]] == [("today", None, 5), (None, "later", 15)]
    assert workflow.discover(config)["count"] == 0 and len(calls) == 5
    monkeypatch.setattr(
        Tomorrow, "today", classmethod(lambda cls: date.today() + timedelta(days=2))
    )
    assert workflow.discover(config)["count"] == 1
    assert len(calls) == 6 and calls[-1][:3] == ("today", None, 5)


@pytest.mark.parametrize("limit", ["JSearchDaily", "JSearchPeriod"])
def test_budget_and_reserve(client, limit):
    config, calls, queue = client
    config.update(JSearchHistoryReserve=2)
    config[limit] = 9
    queue.extend([response(1, cursor="a"), response(2, cursor="b"), response(3, cursor="c")])
    assert workflow.discover(config)["count"] == 3
    assert [c[:3] for c in calls] == [("today", None, 5), ("today", "a", 2), (None, None, 2)]
    assert "limit" in workflow.discover(config)["errors"][0] and len(calls) == 3
    config[limit] = 18
    queue.extend([response(4), response(5)])
    assert workflow.discover(config)["count"] == 2
    assert [c[:3] for c in calls[-2:]] == [("today", "b", 5), (None, "c", 4)]


def test_partial_failure_and_recovery(client):
    config, calls, queue = client
    queue.extend([response(1, cursor="resume"), httpx.Response(429), response(2), response(3)])
    r = workflow.discover(config)
    assert r["count"] == 1 and len(calls) == 2 and "HTTP 429" in r["errors"][0]
    assert workflow.discover(config)["count"] == 2
    assert calls[2][:3] == ("today", "resume", 5)
    with Session() as db:
        assert aggregators.usage(db, "JSearch")["today"] == 30


def test_repeated_token_pauses_only_recent(client):
    config, calls, queue = client
    queue.extend([response(1, cursor="token"), response(2, cursor="token"), response(3)])
    assert "Repeated cursor" in workflow.discover(config)["errors"][0]
    assert workflow.discover(config)["count"] == 1 and calls[-1][:3] == (None, None, 20)


def test_scope_and_restart(client):
    config, calls, queue = client
    config["homeState"] = "NY"
    queue.extend([response(), response(1), response(2), response(), response(3), response(4)])
    for restart in (False, False, True):
        assert not workflow.discover(config, restart=restart)["errors"]
    assert [c[3].endswith("New York, United States") for c in calls] == [
        True,
        True,
        False,
        False,
        True,
        True,
    ]
    assert [c[0] for c in calls] == ["today", None] * 3


def test_finish_local_today_before_switching_areas(client):
    config, calls, queue = client
    config.update(homeState="NY", JSearchHistoryReserve=1, JSearchPages=5)
    queue.extend([response(1, cursor="local"), response(2), response(3), response(4)])
    assert workflow.discover(config)["count"] == 2
    assert workflow.discover(config)["count"] == 1
    assert calls[2][1] == "local" and calls[2][3].endswith("New York, United States")
    config["JSearchHistoryReserve"] = 0
    assert workflow.discover(config)["count"] == 1
    assert calls[3][3].endswith("in United States")


def test_failed_restart_preserves_history(client):
    config, calls, queue = client
    queue.extend([response(1), response(2, cursor="history"), httpx.Response(503), response(3)])
    assert workflow.discover(config)["count"] == 2
    assert workflow.discover(config, restart=True)["errors"]
    assert workflow.discover(config)["count"] == 1
    assert calls[-1][:3] == (None, "history", 20)
