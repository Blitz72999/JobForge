# Simulate multiple Adzuna search windows to verify rotation, history progress and recovery
# after a failed request.
"""Adzuna fixtures only. The simulated clock advances instead of making network calls."""

from datetime import date, datetime, timedelta

import httpx
import pytest
from fastapi.testclient import TestClient

from server import aggregators, expanded, main, workflow
from server.db import Session, add
from server.jobs import Settings


class Clock:
    seconds = 0

    def sleep(self, seconds):
        self.seconds += seconds

    def monotonic(self):
        return self.seconds


@pytest.fixture
def adzuna(monkeypatch):
    clock = Clock()

    class SimulatedTime(datetime):
        @classmethod
        def now(cls, tz=None):
            return datetime.now(tz) + timedelta(seconds=clock.seconds)

    monkeypatch.setattr(expanded, "time", clock)
    monkeypatch.setattr(aggregators, "datetime", SimulatedTime)
    monkeypatch.setattr(aggregators.keyring, "get_password", lambda *_: "test-secret")
    calls = []

    def setup(handler):
        def get(url, params, **kwargs):
            assert url.startswith("https://api.adzuna.com/v1/api/jobs/us/search/")
            calls.append((int(url.rsplit("/", 1)[1]), params))
            return handler(len(calls), params)

        monkeypatch.setattr(aggregators.httpx, "get", get)

    s = Settings(
        boards="",
        Adzuna=True,
        AdzunaPlan="Access",
        AdzunaExpanded=True,
        homeState="VA",
        scheduleApis=True,
    ).model_dump()
    return s, calls, setup, clock


def response(i, total=100000):
    row = dict(
        title="Network Engineer",
        company={"display_name": f"Company {i}"},
        id=str(i),
        redirect_url=f"https://example.org/jobs/{i}",
    )
    return httpx.Response(200, json={"results": [row], "count": total})


def test_access_day_and_rotation(adzuna):
    s, calls, setup, clock = adzuna
    setup(lambda i, p: response(i))
    result = workflow.discover(s, sector="Private")
    assert not result["errors"] and result["count"] == len(calls) == 160
    assert clock.seconds >= 159 * 1.2
    assert len({p["what"] for _, p in calls}) == 9
    assert calls[0][1]["where"] == "Virginia"
    assert any("where" not in p for _, p in calls)
    assert all(p["results_per_page"] == 50 and "cursor" not in p for _, p in calls)
    assert all(
        p["max_days_old"] == 1 and p["sort_by"] == "date" and p["sort_dir"] == "down"
        for _, p in calls[:80]
    )
    assert all("max_days_old" not in p for _, p in calls[80:])
    assert max(n for n, _ in calls) > 1
    assert "160 requests" in result["reports"][0]
    assert workflow.discover(s, scheduled=True)["count"] == 0 and len(calls) == 160
    with Session() as db:
        assert expanded.budget(db, s, "Adzuna") == dict(
            today=160,
            period=160,
            week=160,
            allowance=160,
            remaining=0,
            periodRemaining=4840,
            projected=4960,
        )
        assert not expanded.budget(db, s)["today"]


def test_recent_rollover_and_history(adzuna, monkeypatch):
    s, calls, setup, _ = adzuna
    s.update(AdzunaDaily=4)
    setup(lambda i, p: response(i))
    assert workflow.discover(s, keyword="Linux", nationwide=True)["count"] == 4

    class Tomorrow(date):
        @classmethod
        def today(cls):
            return date.today() + timedelta(days=1)

    monkeypatch.setattr(aggregators, "date", Tomorrow)
    monkeypatch.setattr(expanded, "date", Tomorrow)
    assert workflow.discover(s, keyword="Linux", nationwide=True, scheduled=True)["count"] == 4
    assert [n for n, _ in calls] == [1, 2, 1, 2, 1, 2, 3, 4]
    assert all(p["what"] == "Linux" and "where" not in p for _, p in calls)


def test_error_recovery_and_dedup(adzuna):
    s, calls, setup, _ = adzuna
    setup(
        lambda i, p: (
            httpx.Response(429, text="test-secret") if i == 2 else response(1 if i == 1 else 2, 100)
        )
    )
    first = workflow.discover(s, keyword="IT", location="Boston")
    assert first["count"] == 1 and "429" in first["errors"][0] and "test-secret" not in str(first)
    result = workflow.discover(s, keyword="IT", location="Boston")
    assert all(p["where"] == "Boston" for _, p in calls)
    assert [n for n, _ in calls] == [1, 2, 2, 1, 2]
    assert result["count"] == 1 and "Repeated listings" in result["errors"][0]
    workflow.discover(s, keyword="IT", location="Boston")
    assert len(calls) == 5


def test_recent_only_mode_with_history_reservation(adzuna):
    s, calls, setup, _ = adzuna
    s.update(AdzunaExpanded=False, AdzunaRecentFirst=True, AdzunaHistoryReserve=2, AdzunaPages=5)
    setup(lambda i, p: response(i))
    assert workflow.discover(s)["count"] == 5
    assert workflow.discover(s, scheduled=True)["count"] == 5
    assert [n for n, _ in calls] == [1, 2, 3, 1, 2, 4, 5, 6, 3, 4]
    assert len([p for n, p in calls if "max_days_old" in p]) == 6


def test_minute_and_week(adzuna):
    s, calls, setup, clock = adzuna
    setup(lambda i, p: response(i))
    s.update(AdzunaMinute=1, AdzunaWeek=2)

    def test_call():
        aggregators.private_search("Adzuna", s, "", "", test=True)

    test_call()
    with pytest.raises(aggregators.SourceError, match="minute limit"):
        test_call()
    clock.sleep(61)
    test_call()
    with pytest.raises(aggregators.SourceError, match="7-day"):
        test_call()
    assert len(calls) == 2
    assert workflow.discover(s)["count"] == 0


def test_trial_is_not_renewed_and_switching_plans_preserves_usage(adzuna):
    _, calls, setup, _ = adzuna
    setup(lambda i, p: response(i))
    old = (date.today() - timedelta(days=50)).isoformat()
    with Session.begin() as db:
        for n in range(24):
            add(db, "usage_Adzuna", {old: n + 1}, stamp=old + "T00:00:00+00:00")
    trial = Settings(AdzunaPlan="Free").model_dump()
    aggregators.private_search("Adzuna", trial, "", "", test=True)
    with pytest.raises(aggregators.SourceError, match="trial limit"):
        aggregators.private_search("Adzuna", trial, "", "", test=True)
    assert len(calls) == 1
    with Session() as db:
        assert expanded.budget(db, trial, "Adzuna")["periodRemaining"] == 0
        paid = Settings(AdzunaPlan="Access").model_dump()
        assert expanded.budget(db, paid, "Adzuna")["remaining"] == 159


def test_dashboard_and_validation():
    with TestClient(main.app, base_url="http://localhost:3000") as c:
        c.get("/")
        c.headers["X-JobForge"] = "1"
        s = dict(
            Adzuna=True, AdzunaPlan="Access", AdzunaExpanded=True, AdzunaTopics="network\nNetwork"
        )
        c.post("/api/settings", json=s).raise_for_status()
        assert c.get("/api/search/budget?name=Adzuna").json()["remaining"] == 160
        assert "2 search terms" in c.get("/api/search/next").json()["Adzuna"]
        assert "1 search term " in c.get("/api/search/next?keyword=linux").json()["Adzuna"]
        for invalid in [
            {"AdzunaTopics": "x\n" * 13},
            {"AdzunaPeriod": -1},
            {"AdzunaDaily": 1.2},
            {"AdzunaMinute": 2**53},
            {"AdzunaPlan": "other"},
        ]:
            assert c.post("/api/settings", json=invalid).status_code == 422


def test_small_budget_restart_resets_history_after_success(adzuna):
    s, calls, setup, _ = adzuna
    s.update(AdzunaDaily=2)
    setup(lambda i, p: response(i))
    workflow.discover(s, keyword="IT")
    assert [n for n, _ in calls] == [1, 1]
    s.update(AdzunaDaily=3)
    workflow.discover(s, keyword="IT", restart=True)
    assert calls[-1][1]["max_days_old"] == 1
    assert calls[-1][1]["where"] == "Virginia"
    plan = aggregators.query_plan("Adzuna", s, "IT", "Virginia")
    assert not plan.get("page")


def test_smaller_pages_preserve_offset_and_resume(adzuna):
    s, calls, setup, _ = adzuna

    # The keyword-only probe uses page one. Only the final scoped reply can
    # advance the original position at row 51, now page three at 25 rows.
    def handler(i, params):
        if i > 1 and params.get("results_per_page") == 50:
            return httpx.Response(400, json={"message": "Invalid results_per_page test-secret"})
        if i in (10, 12):
            return httpx.Response(403)
        return response(i)

    setup(handler)
    result = workflow.discover(s, keyword="security", location="New York")
    assert result["count"] == 2 and len(result["errors"]) == 1
    report = result["reports"][0]
    assert "invalid results_per_page" in report and "test-secret" not in str(result)
    assert "3 requests reserved for failed calls" in report
    workflow.discover(s, keyword="security", location="New York")
    assert [(page, p.get("results_per_page")) for page, p in calls] == [
        (1, 50),
        (2, 50),
        (1, None),
        (2, 50),
        *[(3, 25)] * 5,
        (4, 25),
        (4, 25),
        (5, 25),
    ]
    assert s["AdzunaPageSize"] == 50


def test_bad_adzuna_query_is_bounded(adzuna):
    s, calls, setup, _ = adzuna
    setup(lambda i, p: httpx.Response(400, text="where test-secret"))
    result = workflow.discover(s, sector="Private", nationwide=True)
    assert len(calls) == 2 and set(calls[1][1]) == {"app_id", "app_key", "what"}
    assert "where" not in str(result) and "test-secret" not in str(result)
    assert "Diagnostic failed at keyword" in str(result["errors"])


@pytest.mark.parametrize("field", ["sort_by", "sort_dir"])
def test_sort_fallback_keeps_last_good_page(adzuna, field):
    s, calls, setup, _ = adzuna

    def handler(i, p):
        if field in p:
            return httpx.Response(
                400,
                json={
                    "exception": "InvalidParameter",
                    "display": "Invalid " + field + " https://example.org?app_key=test-secret",
                },
            )
        return response(i, 1)

    setup(handler)
    result = workflow.discover(s, keyword="security", location="New York")
    assert not result["errors"] and result["count"] == 2
    assert "Using last working sort" in str(result) and "test-secret" not in str(result)
    fields = ["results_per_page", "where", "max_days_old", "sort_by", "sort_dir"]
    for n in range(fields.index(field) + 2):
        assert set(calls[n + 1][1]) == {"app_key", "app_id", "what", *fields[:n]}
    assert "max_days_old" not in calls[-1][1] and "where" in calls[-1][1]


@pytest.mark.parametrize("field", ["where", "max_days_old"])
def test_probe_never_imports_broader_results(adzuna, field):
    s, calls, setup, _ = adzuna
    setup(lambda i, p: httpx.Response(400) if field in p else response(i, 1))
    result = workflow.discover(s, keyword="security", location="Boston")
    assert result["count"] == (0 if field == "where" else 1)
    assert field + " rejected" in str(result["errors"])
    if field == "max_days_old":
        assert calls[-1][1]["where"] == "Boston" and field not in calls[-1][1]


def test_diagnostic_obeys_budget(adzuna):
    s, calls, setup, _ = adzuna
    s["AdzunaDaily"] = 4
    setup(lambda i, p: httpx.Response(400) if i == 1 else response(i, 1))
    result = workflow.discover(s, keyword="security", nationwide=True)
    assert len(calls) == 3 and result["count"] == 1
    assert "allocation exhausted" in str(result["errors"])


def test_sort_resume_uses_saved_order(adzuna):
    s, calls, setup, _ = adzuna

    def handler(i, p):
        if "sort_dir" in p:
            return httpx.Response(400)
        return httpx.Response(429) if i in (7, 9) else response(i)

    setup(handler)
    # Nationwide omits location. After a quota interruption resume page two
    # without probing again or silently changing the sort order.
    for _ in range(2):
        workflow.discover(s, keyword="IT", nationwide=True)
    assert len(calls) == 9 and calls[7][0] == 2
    assert all("where" not in p for _, p in calls)
    assert calls[7][1]["sort_by"] == "date" and "sort_dir" not in calls[7][1]


def test_quota_error_during_probe_stops_immediately(adzuna):
    s, calls, setup, _ = adzuna
    setup(lambda i, p: httpx.Response(400 if i == 1 else 429))
    result = workflow.discover(s, sector="Private")
    assert len(calls) == 2 and "429" in str(result["errors"])
    with Session() as db:
        assert expanded.budget(db, s, "Adzuna")["today"] == 2
