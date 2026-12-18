# Simulate a JSearch budget across fresh results and historical pages, including overlap and
# early exhaustion.
"""Simulated JSearch calls, including a full 300-credit refresh."""

from datetime import date, timedelta

import httpx
import pytest
from fastapi.testclient import TestClient

from server import aggregators, expanded, main, workflow
from server.db import Session, add, rows
from server.jobs import Settings


@pytest.fixture
def search(monkeypatch):
    settings = Settings(
        boards="",
        homeState="VA",
        JSearch=True,
        JSearchExpanded=True,
        JSearchDaily=300,
        JSearchPeriod=10000,
        scheduleApis=True,
    ).model_dump()
    calls = []

    def setup(handler):
        def get(url, params, **kwargs):
            calls.append(params)
            return handler(len(calls), params)

        monkeypatch.setattr(aggregators.httpx, "get", get)

    monkeypatch.setattr(aggregators.keyring, "get_password", lambda *_: "fixture-secret")
    monkeypatch.setattr(
        expanded, "time", type("Clock", (), {"sleep": lambda seconds: None, "monotonic": lambda: 1})
    )
    return settings, calls, setup


def response(i, cursor=None, n=1):
    jobs = [
        dict(
            job_title="Network Engineer",
            employer_name="Test",
            job_id=str(i * 1000 + k),
            job_apply_link=f"https://example.org/jobs/{i}/{k}",
        )
        for k in range(n)
    ]
    return httpx.Response(200, json={"data": {"jobs": jobs, "cursor": cursor}})


def test_full_day(search):
    s, calls, setup = search
    setup(lambda i, p: response(i, f"private-marker-{i}", p["num_pages"] * 10))
    result = workflow.discover(s, sector="Private")
    assert not result["errors"] and result["count"] == 3000
    assert len(result["reports"]) == 1 and "private-marker" not in str(result)
    assert all(1 <= p["num_pages"] <= 20 for p in calls)
    assert "largest response 200" in result["reports"][0]
    assert "switched" not in result["reports"][0]

    def total(recent, local=None):
        return sum(
            p["num_pages"]
            for p in calls
            if (p.get("date_posted") == "today") == recent
            and (local is None or ("Virginia" in p["query"]) == local)
        )

    assert (total(True, True), total(True, False), total(False)) == (50, 100, 150)
    assert len(set(p["query"] for p in calls)) > 3
    before = len(calls)
    assert workflow.discover(s, scheduled=True)["count"] == 0 and len(calls) == before
    with Session() as db:
        assert expanded.budget(db, s) == dict(
            today=300, period=300, allowance=300, remaining=0, periodRemaining=9700, projected=9300
        )
        assert len(list(rows(db, "job"))) == 3000


def test_early_exhaustion_and_overlap(search):
    s, calls, setup = search
    setup(lambda i, p: response(1))
    result = workflow.discover(s, keyword="network")
    assert result["count"] == 1 and len(calls) == 4 and not result["errors"]
    assert "no more active" in result["reports"][0]
    assert workflow.discover(s, keyword="network")["count"] == 0 and len(calls) == 4
    assert all(p["query"].startswith("network in ") for p in calls)
    workflow.discover(s, keyword="network", restart=True)
    assert len(calls) == 8


def test_unused_daily_goes_to_history(search):
    s, calls, setup = search
    setup(lambda i, p: response(i, None if "date_posted" in p else str(i)))
    result = workflow.discover(s, keyword="network", scheduled=True)
    assert "history 260" in result["reports"][0] and not result["errors"]
    assert sum(p["num_pages"] for p in calls) == 300
    assert any("cursor" in p for p in calls)


def test_scoped_refresh_and_reallocation(search):
    s, calls, setup = search
    setup(lambda i, p: response(i, str(i) if "date_posted" in p else None))
    result = workflow.discover(s, keyword="cloud", location="Austin, TX")
    # The sparse response triggers single-page continuation. One history
    # credit finishes that scope, leaving the other 299 for local postings.
    assert "local today 299" in result["reports"][0]
    assert "history 1" in result["reports"][0]
    assert calls[0]["num_pages"] == 20 and all(p["num_pages"] == 1 for p in calls[1:])
    assert all(p["query"] == "cloud in Austin, TX" for p in calls)
    assert sum(p["num_pages"] for p in calls) == 300


def test_budget_adapts(search):
    s, _, _ = search
    with Session.begin() as db:
        add(
            db,
            "usage_JSearch",
            {(date.today() - timedelta(days=1)).isoformat(): 4000, date.today().isoformat(): 15},
        )
        result = expanded.budget(db, s)
        assert result["allowance"] == 200 and result["remaining"] == 185
        s["JSearchPeriod"] = 4000
        assert expanded.budget(db, s)["remaining"] == 0


def test_provider_error_preserves_jobs_and_cursors(search):
    s, calls, setup = search
    setup(
        lambda i, p: httpx.Response(429) if i == 2 else response(i, "progress" if i == 1 else None)
    )
    result = workflow.discover(s, keyword="network", nationwide=True)
    assert len(calls) == 2 and "429" in result["errors"][0] and result["count"] == 1
    # Keep the first reservation, then charge the failed single-page attempt.
    assert [p["num_pages"] for p in calls] == [20, 1]
    assert "21 credits reserved" in result["reports"][0]
    workflow.discover(s, keyword="network", nationwide=True)
    assert calls[2]["cursor"] == "progress"
    assert all("Virginia" not in p["query"] for p in calls)


def test_repeated_results_pause(search):
    s, calls, setup = search
    setup(lambda i, p: response(1, str(i)))
    result = workflow.discover(s, keyword="network", nationwide=True)
    assert len(calls) == 4 and result["count"] == 1
    assert len(result["errors"]) == 2 and all("Repeated listings" in e for e in result["errors"])
    workflow.discover(s, keyword="network", nationwide=True)
    assert len(calls) == 4


def test_budget_endpoint_and_topics(search):
    s, _, _ = search
    s.update(JSearchTopics="NETWORK\nnetwork\ncloud\n", apiQuery="network")
    with TestClient(main.app, base_url="http://localhost:3000") as c:
        c.get("/")
        c.headers["X-JobForge"] = "1"
        assert not c.get("/api/state").json()["settings"]["JSearchExpanded"]
        c.post("/api/settings", json=s).raise_for_status()
        assert c.get("/api/search/budget").json()["projected"] == 9300
        assert "2 search terms" in c.get("/api/search/next").json()["JSearch"]
        assert "1 search term " in c.get("/api/search/next?keyword=linux").json()["JSearch"]
        assert c.post("/api/settings", json={**s, "JSearchTopics": "x\n" * 13}).status_code == 422


def test_empty_continuation_stops(search):
    s, calls, setup = search
    setup(lambda i, p: response(i, str(i), 0))
    r = workflow.discover(s, keyword="help desk", nationwide=True)
    assert len(calls) == 4 and len(r["errors"]) == 2
    assert "empty batches" in r["errors"][0]


def test_candidate_index_agrees_with_original_comparison():
    from itertools import product
    from types import SimpleNamespace

    from server.jobs import JobIndex, same

    jobs = [
        dict(
            company=company,
            source=source,
            title="Network Engineer",
            location=city,
            url=url,
            requisition=req,
        )
        for company, source, city, url, req in product(
            ["Test", "Other"],
            ["JSearch · Test", "Adzuna", "Greenhouse"],
            ["", "Boston"],
            ["", "https://example.org/a", "https://example.org/a?x", "https://example.org/b"],
            ["", "42", "43"],
        )
    ]
    records = [SimpleNamespace(body=j) for j in jobs]
    index = JobIndex(records)
    for job in jobs:
        assert [r for r in index.candidates(job) if same(job, r.body)] == [
            r for r in records if same(job, r.body)
        ]


def test_custom_credit_limits_and_existing_reservations():
    with TestClient(main.app, base_url="http://localhost:3000") as c:
        c.get("/")
        c.headers["X-JobForge"] = "1"
        settings = {"JSearchExpanded": True, "JSearchDaily": 12000, "JSearchPeriod": 400000}
        c.post("/api/settings", json=settings).raise_for_status()
        assert c.get("/api/search/budget").json()["remaining"] == 12000
        with Session.begin() as db:
            add(db, "usage_JSearch", {date.today().isoformat(): 8})
        c.post(
            "/api/settings", json={**settings, "JSearchDaily": 6, "JSearchPeriod": 200}
        ).raise_for_status()
        budget = c.get("/api/search/budget").json()
        assert budget["remaining"] == 0 and budget["periodRemaining"] == 192
        for value in [-1, 1.25, 2**53]:
            assert c.post("/api/settings", json={"JSearchPeriod": value}).status_code == 422


def test_pro_ten_results_per_call_continues_under_budget(search):
    # Model a provider returning 10 despite a 20-page request. Follow each
    # distinct cursor with one reserved unit and never recycle a spent page.
    s, calls, setup = search
    setup(lambda i, p: response(i, f"token-{i}", 10))
    result = workflow.discover(s, keyword="network", nationwide=True)
    assert not result["errors"]
    assert len(calls) == 281 and result["count"] == 2810
    assert calls[0]["num_pages"] == 20
    assert calls[1]["cursor"] == "token-1"
    assert all(p["num_pages"] == 1 for p in calls[1:])
    assert sum(p["num_pages"] for p in calls) == 300
    assert "2810 returned before filtering" in result["reports"][0]
    assert "largest response 10" in result["reports"][0]
    assert "switched to single pages" in result["reports"][0]
    assert "token-" not in str(result)


def test_expanded_batch_cap_and_nested_cursor(search):
    s, calls, setup = search
    s.update(JSearchBatchPages=5, JSearchDaily=20)

    def respond(i, params):
        data = response(i, "continue" if i % 2 else None, params["num_pages"] * 10).json()
        # Top-level metadata can echo an earlier cursor. Respect the actual
        # nested page token including the null end-of-results marker.
        return httpx.Response(200, json={**data, "cursor": "old"})

    setup(respond)
    result = workflow.discover(s, keyword="network", nationwide=True)
    assert not result["errors"] and result["count"] == 200
    assert [p["num_pages"] for p in calls] == [5] * 4
    assert [p.get("cursor") for p in calls] == [None, "continue", None, "continue"]
    assert "largest response 50" in result["reports"][0]
    assert workflow.discover(s, keyword="network", nationwide=True)["count"] == 0


def test_timeout_recovery_and_backoff(search, monkeypatch):
    s, calls, setup = search
    delays = []
    monkeypatch.setattr(expanded.time, "sleep", delays.append)
    setup(lambda i, p: httpx.Response(504, text="fixture-secret") if i <= 2 else response(i))
    result = workflow.discover(s, keyword="security engineer", location="New York")
    assert [p["num_pages"] for p in calls] == [20, 5, 1, 1]
    assert delays[:2] == [1, 2]
    assert not result["errors"] and result["count"] == 2
    report = result["reports"][0]
    assert "HTTP 504" in report and "fixture-secret" not in report
    assert (
        "2 credits reserved for successful calls" in report
        and "25 credits reserved for failed calls" in report
    )
    with Session() as db:
        assert expanded.budget(db, s)["today"] == 27


def test_outage_moves_on_then_stops(search):
    s, calls, setup = search
    setup(lambda i, p: httpx.Response(503))
    result = workflow.discover(s, sector="Private")
    assert len(calls) == 6 and calls[0]["query"] != calls[3]["query"]
    assert "Provider paused" in str(result["errors"])
    assert "29 credits reserved for failed calls" in result["reports"][0]


def test_rejected_topic_does_not_block_other_topics(search):
    s, calls, setup = search
    setup(lambda i, p: httpx.Response(422) if i == 1 else response(i))
    result = workflow.discover(s, sector="Private")
    assert len(result["errors"]) == 1 and result["count"] > 0
    assert calls[0]["query"] != calls[1]["query"]


def test_retry_respects_last_credit(search):
    s, calls, setup = search
    s["JSearchDaily"] = 3
    setup(lambda i, p: httpx.Response(504))
    result = workflow.discover(s, keyword="engineer", nationwide=True)
    assert sum(p["num_pages"] for p in calls) == 3
    assert "3 credits reserved for failed calls" in result["reports"][0]
