# Use provider fixtures to check request construction, schedule limits, paused sources and
# error reporting.
from datetime import date, timedelta
from types import SimpleNamespace

import httpx
from fastapi.testclient import TestClient

from server import aggregators, main, workflow
from server.db import Session, add
from server.jobs import Settings


def test_api_sources(monkeypatch):
    vault = {}
    requests = []
    monkeypatch.setattr(main, "os", SimpleNamespace(name="nt"))
    monkeypatch.setattr(main.keyring, "set_password", lambda app, k, v: vault.update({k: v}))
    monkeypatch.setattr(main.keyring, "get_password", lambda app, k: vault.get(k))
    monkeypatch.setattr(main.keyring, "delete_password", lambda app, k: vault.pop(k))

    def fake(url, params, headers, **opts):
        assert not opts["follow_redirects"]
        requests.append(url)
        if "openwebninja" in url:
            assert headers["x-api-key"] == "secret-test-key" and "Boston" in params["query"]
            body = {
                "status": "OK",
                "data": [
                    {
                        "job_title": "Network Engineer",
                        "employer_name": "Fixture",
                        "job_city": "Boston",
                        "job_state": "MA",
                        "job_country": "US",
                        "job_id": "abc",
                        "job_publisher": "LinkedIn",
                        "job_apply_link": "https://example.org/1",
                        "job_highlights": {"Qualifications": ["Linux required"]},
                    },
                    {"job_title": "Incomplete"},
                ],
            }
        else:
            assert (
                params["app_key"] == "secret-test-key"
                and params["app_id"] == "fixture-app-id"
                and params["where"] == "Boston"
            )
            body = {
                "results": [
                    dict(
                        id=7,
                        title="Network Engineer",
                        company={"display_name": "Fixture"},
                        location={"display_name": "Boston, MA"},
                        redirect_url="https://example.org/2",
                    ),
                    dict(
                        id=8,
                        title="IT Support",
                        company={"display_name": "Another"},
                        location={"display_name": "Boston, MA"},
                        redirect_url="https://example.org/3",
                        salary_min=99999,
                        salary_is_predicted=1,
                    ),
                ]
            }
        return httpx.Response(200, json=body, request=httpx.Request("GET", url))

    monkeypatch.setattr(aggregators.httpx, "get", fake)
    with TestClient(main.app, base_url="http://localhost:3000") as c:
        c.get("/")
        c.headers["X-JobForge"] = "1"
        for name in ("Adzuna", "JSearch"):
            c.post(
                "/api/providers/" + name, json={"key": "secret-test-key", "appId": "fixture-app-id"}
            ).raise_for_status()
        status = c.get("/api/providers")
        assert status.json()["Adzuna"]["ready"] and "secret-test-key" not in status.text
        c.post(
            "/api/settings",
            json={
                "boards": "",
                "JSearch": True,
                "JSearchRecentFirst": False,
                "Adzuna": True,
                "AdzunaDaily": 1,
                "JSearchPeriod": 1,
            },
        ).raise_for_status()
        path = "/api/search?sector=Private&keyword=network&location=Boston"
        result = c.post(path).json()
        assert result["count"] == 2 and not result["errors"] and len(result["reports"]) == 2
        jobs = c.get("/api/state").json()["jobs"]
        assert (
            jobs[0]["salary"] == ""
            and jobs[1]["source"] == "JSearch · LinkedIn"
            and jobs[1]["skills"] == "Linux"
            and jobs[1]["country"] == "US"
        )
        finished = c.post(path).json()
        assert not finished["errors"] and len(finished["reports"]) == 2
        assert all("end of results" in r for r in finished["reports"])
        assert len(c.post(path + "&restart=true").json()["errors"]) == 2 and len(requests) == 2
        assert c.get("/api/providers").json()["JSearch"]["today"] == 1
        c.delete("/api/providers/JSearch").raise_for_status()
        assert not c.get("/api/providers").json()["JSearch"]["ready"]
        assert "secret-test-key" not in c.get("/api/state").text


def test_schedule_limits(monkeypatch):
    s = Settings(boards="", JSearch=True, JSearchDaily=1, JSearchPeriod=1).model_dump()
    monkeypatch.setattr(aggregators.keyring, "get_password", lambda *args: "test-key")
    calls = []

    def fail(*args, **kwargs):
        calls.append(1)
        return httpx.Response(429)

    monkeypatch.setattr(aggregators.httpx, "get", fail)
    assert workflow.discover(s, scheduled=True)["errors"] == [] and not calls
    s["scheduleApis"] = True
    with Session.begin() as db:
        add(db, "usage_JSearch", {(date.today() - timedelta(days=31)).isoformat(): 1})
    assert "quota" in workflow.discover(s, scheduled=True)["errors"][0]
    assert "limit" in workflow.discover(s, scheduled=True)["errors"][0]
    assert len(calls) == 1
    monkeypatch.setattr(workflow, "fetch", lambda *args: [])
    assert workflow.discover(s, sector="Federal")["errors"] == []


def test_paused_boards(monkeypatch):
    seen = []
    monkeypatch.setattr(workflow, "fetch", lambda line, term: seen.append(line) or [])
    s = Settings(
        boards="Greenhouse okta\nLever fixture\nUSAJOBS 2210", pausedFeeds=["Lever", "USAJOBS"]
    ).model_dump()
    workflow.discover(s, scheduled=True)
    assert seen == ["Greenhouse okta"]
    assert workflow.discover(s, sector="Federal")["errors"]


def test_tracking_and_provider_diagnostics(monkeypatch):
    monkeypatch.setattr(main, "os", SimpleNamespace(name="nt"))
    monkeypatch.setattr(
        aggregators.keyring,
        "get_password",
        lambda app, k: "6eda9a47" if k == "adzuna_id" else "private-test-key",
    )
    row = dict(
        title="Network Engineer",
        company={"display_name": "Test"},
        redirect_url="https://example.org/jobs/land/ad/42?v=abc%2B2&utm_medium=api&utm_source=6eda9a47",
    )
    responses = iter(
        [
            httpx.Response(200, json={"results": [row]}),
            httpx.Response(200, json={"results": [row]}),
            httpx.Response(
                200,
                json={
                    "data": {
                        "jobs": [
                            {
                                "job_title": "IT Specialist",
                                "employer_name": "Test",
                                "job_google_link": "https://example.org/job",
                            }
                        ]
                    }
                },
            ),
            httpx.Response(403, text="private-test-key"),
            httpx.Response(502, text="private-test-key"),
            httpx.Response(200, text="<html>private-test-key</html>"),
            httpx.Response(200, json={"data": []}),
        ]
    )
    monkeypatch.setattr(aggregators.httpx, "get", lambda *args, **kwargs: next(responses))
    with TestClient(main.app, base_url="http://localhost:3000") as c:
        c.get("/")
        c.headers["X-JobForge"] = "1"

        def test(name):
            return c.post("/api/providers/" + name + "/test").raise_for_status().json()["message"]

        assert "1 readable" in test("Adzuna")
        assert not c.get("/api/state").json()["jobs"]
        c.post("/api/settings", json={"boards": "", "Adzuna": True}).raise_for_status()
        assert c.post("/api/search?sector=Private").json()["count"] == 1
        assert (
            c.get("/api/state").json()["jobs"][0]["url"]
            == "https://example.org/jobs/land/ad/42?v=abc%2B2&utm_medium=api"
        )
        for expected in [
            "1 readable",
            "HTTP 403",
            "HTTP 502",
            "Expected JSON",
            "0 readable",
            "Daily request limit",
        ]:
            assert expected in test("JSearch")
        state = c.get("/api/state").text
        assert "private-test-key" not in state and "6eda9a47" not in state


def test_private_search_excludes_usajobs_but_keeps_cursor(monkeypatch):
    # Providers can echo an excluded publisher or hide it in apply options.
    # An ordinary contractor mentioning an agency must stay in private search.
    base = dict(
        job_title="IT Specialist", employer_name="Agency", job_apply_link="https://example.org/job"
    )
    federal = [
        dict(base, job_publisher="USAJobs"),
        dict(base, apply_options=[{"apply_link": "https://www.usajobs.gov:443/job/234"}]),
    ]
    private = dict(base, job_publisher="Other", job_description="Partner with USAJOBS.")

    def fake(url, params, **opts):
        assert "USAJobs" in params["exclude_job_publishers"].split(",")
        second = params.get("cursor") == "next"
        return httpx.Response(
            200,
            json={
                "data": {
                    "jobs": federal + ([private] if second else []),
                    "cursor": None if second else "next",
                }
            },
        )

    monkeypatch.setattr(aggregators.httpx, "get", fake)
    metrics = {}

    def page(cursor):
        return aggregators.private_page(
            "JSearch", {}, "IT", "", ["fixturekey"], 1, cursor, 1, today=True, metrics=metrics
        )

    jobs, cursor, more = page("")
    assert not jobs and more and cursor == "next" and metrics["returned"] == 2
    jobs, _, more = page(cursor)
    assert not more and [j.source for j in jobs] == ["JSearch · Other"]
