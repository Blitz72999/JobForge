# Follow saved search positions from state results into national coverage and detect batches
# that repeat out of sequence.
import httpx
import pytest

from server import aggregators, workflow
from server.jobs import Settings


@pytest.fixture
def config(monkeypatch):
    monkeypatch.setattr(aggregators.keyring, "get_password", lambda *a: "fixture-secret")
    return Settings(
        boards="",
        homeState="NY",
        JSearch=True,
        JSearchRecentFirst=False,
        JSearchPages=20,
        JSearchDaily=150,
        scheduleApis=True,
    ).model_dump()


def response(n, token=""):
    job = dict(
        job_title="Network Engineer",
        employer_name=f"Org {n}",
        job_apply_link=f"https://example.org/jobs/{n}",
        job_id=str(n),
    )
    return httpx.Response(200, json={"data": {"jobs": [job], "cursor": token}})


def test_state_then_us(config, monkeypatch):
    calls = []

    def get(url, params, **kw):
        calls.append(params)
        return response(len(calls), "opaque-marker" if len(calls) == 1 else "")

    monkeypatch.setattr(aggregators.httpx, "get", get)
    for i in range(3):
        result = workflow.discover(config, scheduled=i == 1)
        assert result["count"] == 1 and "opaque-marker" not in str(result)
    assert [p.get("cursor") for p in calls] == [None, "opaque-marker", None]
    assert all(p["num_pages"] == 20 for p in calls)
    assert all("New York, United States" in p["query"] for p in calls[:2])
    assert calls[2]["query"] == "information technology in United States"
    assert "end of results" in workflow.discover(config)["reports"][0]
    assert len(calls) == 3
    workflow.discover(config, restart=True)
    assert calls[3] == calls[0]
    workflow.discover(config, location="Albany")
    assert calls[4]["query"].endswith("in Albany")


@pytest.mark.parametrize("issue", ["expired", "repeated"])
def test_pause(config, monkeypatch, issue):
    calls = []

    def get(url, params, **kw):
        calls.append(params)
        if issue == "expired" and len(calls) > 1:
            return httpx.Response(400)
        return response(len(calls), "opaque-marker")

    monkeypatch.setattr(aggregators.httpx, "get", get)
    assert not workflow.discover(config)["errors"]
    assert workflow.discover(config)["errors"]
    assert "paused" in workflow.discover(config)["reports"][0]
    assert len(calls) == 2
    workflow.discover(config, nationwide=True)
    assert "New York" not in calls[-1]["query"] and "cursor" not in calls[-1]


def test_adzuna_positions(config, monkeypatch):
    config.update(JSearch=False, Adzuna=True, AdzunaPageSize=1, AdzunaDaily=10)
    calls = []

    def get(url, params, **kw):
        page = url.split("/")[-1]
        calls.append((page, params.get("where")))
        if len(calls) == 3:
            return httpx.Response(503)
        row = dict(
            title="Security Analyst",
            company={"display_name": "Org " + page},
            redirect_url="https://example.org/jobs/" + page,
            id=page,
        )
        return httpx.Response(200, json={"count": 2, "results": [row]})

    monkeypatch.setattr(aggregators.httpx, "get", get)
    assert workflow.discover(config)["count"] == 1
    aggregators.private_search("Adzuna", config, "", "", test=True)
    assert workflow.discover(config)["errors"]
    assert workflow.discover(config)["count"] == 1
    workflow.discover(config)
    assert calls == [
        ("1", "New York"),
        ("1", "New York"),
        ("2", "New York"),
        ("2", "New York"),
        ("1", None),
    ]


def test_nonconsecutive_repeated_batch(config, monkeypatch):
    calls = []

    def get(url, params, **kw):
        calls.append(params)
        return response(len(calls) % 2, f"token-{len(calls)}")

    monkeypatch.setattr(aggregators.httpx, "get", get)
    assert workflow.discover(config)["count"] == 1
    assert workflow.discover(config)["count"] == 1
    assert "Repeated listings" in workflow.discover(config)["errors"][0]
    assert "paused" in workflow.discover(config, scheduled=True)["reports"][0]
    assert len(calls) == 3
