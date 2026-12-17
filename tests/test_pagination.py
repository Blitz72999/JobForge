# Simulate cursor overlap, loops and final pages to check that pagination stops safely and
# respects usage limits.
import httpx
import pytest

from server import aggregators, feeds, workflow
from server.db import Session, rows
from server.jobs import Settings


def jrow(i):
    return dict(
        job_title="IT Specialist",
        employer_name="Test",
        job_id=str(i),
        job_apply_link=f"https://example.org/{i}",
    )


def adrow(i):
    return dict(
        title="Network Engineer",
        company={"display_name": "Example"},
        id=i,
        redirect_url=f"https://example.org/job/{i}",
    )


@pytest.fixture
def query(monkeypatch):
    monkeypatch.setattr(aggregators.keyring, "get_password", lambda *_: "fixture-secret")
    calls = []

    def run(name, handler, *, scheduled=False, **options):
        def request(url, params, **kwargs):
            calls.append((url, params))
            return handler(len(calls))

        monkeypatch.setattr(aggregators.httpx, "get", request)
        options.setdefault("singleApiRequest", False)
        options.setdefault("JSearchRecentFirst", False)
        s = Settings(boards="", scheduleApis=scheduled, **{name: True}, **options).model_dump()
        report = workflow.discover(
            s, keyword="network", location="Boston", sector="Private", scheduled=scheduled
        )
        with Session() as db:
            assert aggregators.usage(db, name)["today"] == sum(
                p.get("num_pages", 1) for _, p in calls
            )
        return calls, report

    return run


def test_jsearch_cursor_and_overlap(query):
    pages = [
        dict(data=[jrow(1)], cursor="abc"),
        dict(data={"jobs": [], "cursor": "def"}),
        dict(data=[jrow(1), jrow(2)]),
    ]
    calls, r = query("JSearch", lambda i: httpx.Response(200, json=pages[i - 1]))
    assert [p.get("cursor") for _, p in calls] == [None, "abc", "def"]
    assert all(p["query"] == "network in Boston" for _, p in calls)
    assert r["count"] == 2 and not r["errors"] and "3 pages" in r["reports"][0]


def test_cursor_loop_stops(query):
    calls, r = query(
        "JSearch", lambda i: httpx.Response(200, json=dict(data=[jrow(i)], cursor="hidden-cursor"))
    )
    assert len(calls) == 2 and r["count"] == 2
    assert "Repeated cursor" in r["errors"][0] and "hidden-cursor" not in str(r)


def test_adzuna_last_page(query):
    calls, r = query(
        "Adzuna",
        lambda i: httpx.Response(
            200,
            json=dict(results=[adrow(k) for k in range((i - 1) * 50, min(i * 50, 101))], count=101),
        ),
    )
    assert [url.split("/")[-1] for url, _ in calls] == ["1", "2", "3"]
    assert all(
        p["where"] == "Boston" and p["what"] == "network" and p["results_per_page"] == 50
        for _, p in calls
    )
    assert r["count"] == 101 and not r["errors"]


def test_scheduled_depth(query):
    calls, r = query(
        "Adzuna",
        lambda i: httpx.Response(200, json=dict(results=[adrow(i)], count=900)),
        scheduled=True,
        AdzunaPages=2,
    )
    assert len(calls) == r["count"] == 2 and "page limit reached" in r["reports"][0]


@pytest.mark.parametrize("limit", ["JSearchDaily", "JSearchPeriod"])
def test_quota_preserves_preceding_pages(query, limit):
    calls, r = query(
        "JSearch",
        lambda i: httpx.Response(200, json=dict(data=[jrow(i)], cursor=str(i))),
        **{limit: 2},
    )
    assert len(calls) == r["count"] == 2 and "limit reached" in r["errors"][0]
    with Session() as db:
        assert len(list(rows(db, "job"))) == 2


def test_late_failure(query):
    calls, r = query(
        "Adzuna",
        lambda i: (
            httpx.Response(200, json=dict(results=[adrow(i)], count=95))
            if i == 1
            else httpx.Response(429, text="fixture-secret")
        ),
    )
    assert len(calls) == 2 and r["count"] == 1 and "HTTP 429" in r["errors"][0]
    assert "fixture-secret" not in str(r)


def test_test_button_only_requests_one_page(monkeypatch):
    monkeypatch.setattr(aggregators.keyring, "get_password", lambda *_: "fixture-secret")
    monkeypatch.setattr(
        aggregators.httpx,
        "get",
        lambda *a, **kw: httpx.Response(200, json=dict(data=[jrow(1)], cursor="next")),
    )
    jobs, n, more = aggregators.private_search(
        "JSearch", Settings().model_dump(), "", "", test=True
    )
    assert len(jobs) == n == 1 and more
    with Session() as db:
        assert aggregators.usage(db, "JSearch")["today"] == 1


def test_smart_offsets_before_it_filter(monkeypatch):
    def get(url, **kwargs):
        assert url.endswith("limit=100&offset=1")
        return httpx.Response(
            200,
            request=httpx.Request("GET", url),
            json={
                "offset": 1,
                "content": [
                    dict(
                        id="123",
                        name="Network Engineer",
                        company={"name": "Example"},
                        location={"city": "Boston"},
                        releasedDate="2026-01-01",
                    )
                ],
            },
        )

    monkeypatch.setattr(feeds.httpx, "get", get)
    jobs = feeds.smart_pages(
        "https://example.org/?limit=100",
        "example",
        {"content": [dict(id="22", name="Accountant")], "totalFound": 2},
    )
    assert len(jobs) == 1 and jobs[0].requisition == "123"


def test_one_call_per_provider_with_full_batches(monkeypatch):
    monkeypatch.setattr(aggregators.keyring, "get_password", lambda *_: "fixture-secret")
    calls = []

    def request(url, params, **kwargs):
        calls.append(url)
        if "openwebninja" in url:
            assert params["num_pages"] == 20 and "cursor" not in params
            return httpx.Response(
                200,
                json={
                    "status": "OK",
                    "data": {"jobs": [jrow(i) for i in range(200)], "cursor": "more"},
                },
            )
        assert url.endswith("/search/1") and params["results_per_page"] == 50
        return httpx.Response(200, json={"results": [adrow(i) for i in range(50)], "count": 400})

    monkeypatch.setattr(aggregators.httpx, "get", request)
    s = Settings(
        boards="",
        JSearch=True,
        JSearchRecentFirst=False,
        Adzuna=True,
        JSearchPages=20,
        JSearchDaily=20,
    ).model_dump()
    report = workflow.discover(s, sector="Private")
    assert len(calls) == 2 and report["count"] == 250 and not report["errors"]
    assert all("1 request" in msg for msg in report["reports"])
    with Session() as db:
        assert aggregators.usage(db, "JSearch")["today"] == 20
        assert aggregators.usage(db, "Adzuna")["today"] == 1


@pytest.mark.parametrize("limit", ["JSearchDaily", "JSearchPeriod"])
def test_batch_fits_remaining_budget(monkeypatch, limit):
    monkeypatch.setattr(aggregators.keyring, "get_password", lambda *_: "fixture-secret")
    calls = []

    def request(url, params, **kwargs):
        calls.append(params["num_pages"])
        return httpx.Response(200, json={"data": {"jobs": [jrow(1)], "cursor": "continue"}})

    monkeypatch.setattr(aggregators.httpx, "get", request)
    s = Settings(boards="", JSearch=True, **{limit: 4}).model_dump()
    aggregators.private_search("JSearch", s, "", "", test=True)
    assert workflow.discover(s, sector="Private")["count"] == 1
    assert "limit" in workflow.discover(s, sector="Private")["errors"][0]
    assert calls == [1, 3]


def test_one_call_custom_adzuna_page_size(query):
    calls, r = query(
        "Adzuna",
        lambda i: httpx.Response(200, json=dict(results=[adrow(i)], count=950)),
        scheduled=True,
        singleApiRequest=True,
        AdzunaPageSize=100,
    )
    assert len(calls) == 1 and calls[0][1]["results_per_page"] == 100
    assert r["count"] == 1 and "more available" in r["reports"][0]


def test_batch_failure_no_retries(query):
    calls, r = query(
        "JSearch", lambda i: httpx.Response(429, text="fixture-secret"), singleApiRequest=True
    )
    assert len(calls) == 1 and calls[0][1]["num_pages"] == 5
    assert "HTTP 429" in r["errors"][0] and "fixture-secret" not in str(r)
