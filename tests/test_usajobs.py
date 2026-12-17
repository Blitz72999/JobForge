# Use a multi-page federal response to check full coverage, travel categories and recovery from
# a later page failure.
from collections import Counter

import httpx
import pytest

from server import feeds, workflow
from server.db import Session, rows
from server.jobs import IT_SERIES, Settings


def item(i, **details):
    return dict(
        MatchedObjectId=str(i),
        MatchedObjectDescriptor=dict(
            PositionTitle="IT Specialist",
            OrganizationName="Agency",
            PositionID=f"REF{i}",
            PositionURI=f"https://example.org/{i}",
            PositionLocationDisplay="Multiple locations",
            PositionLocation=[dict(CountryCode="United States")],
            JobCategory=[dict(Code="2200"), dict(Code="2210")],
            UserArea=dict(Details=details),
            PublicationStartDate="2026-01-01",
            ApplicationCloseDate="2030-01-01",
        ),
    )


@pytest.fixture
def api(monkeypatch):
    monkeypatch.setattr(feeds.keyring, "get_password", lambda *_: "test")

    def install(handler):
        def get(url, params, **kwargs):
            return httpx.Response(
                200, request=httpx.Request("GET", url), json={"SearchResult": handler(params)}
            )

        monkeypatch.setattr(feeds.httpx, "get", get)

    return install


def test_all_361_and_travel_counts(api):
    calls = []
    codes = [0] * 68 + [1] * 227 + [2] * 59 + [5] * 6 + [7]

    def page(p):
        assert p["Keyword"] == "network" and p["JobCategoryCode"] == "2210"
        start = (p["Page"] - 1) * p["ResultsPerPage"]
        calls.append(p["Page"])
        return dict(
            SearchResultCountAll=361,
            UserArea=dict(NumberOfPages="4"),
            SearchResultItems=[
                item(i, TravelCode=c) for i, c in enumerate(codes[start : start + 100], start)
            ],
        )

    api(page)
    s = Settings().model_dump()
    result = workflow.discover(s, keyword="network", sector="Federal", series="2210")
    assert result["count"] == 361 and not result["errors"] and calls == [1, 2, 3, 4]
    with Session() as db:
        stored = [r.body for r in rows(db, "job")]
    assert all(j["series"] == "2210" and j["country"] == "United States" for j in stored)
    tally = Counter(j["travel"] for j in stored)
    assert [tally[label] for label in feeds.TRAVEL.values()] == [68, 227, 59, 6, 1, 0]


def test_later_page_failure_and_repair(api):
    def page(p):
        if p["Page"] == 2:
            raise httpx.ReadTimeout("timeout")
        return dict(
            UserArea=dict(NumberOfPages="2"), SearchResultItems=[item(1, TravelPercentage="1")]
        )

    api(page)
    s = Settings().model_dump()
    result = workflow.discover(s, sector="Federal")
    assert result["count"] == 1 and "Incomplete search" in result["errors"][0]
    with Session.begin() as db:
        r = rows(db, "job").first()
        r.body = dict(r.body, series="2200", travel="", country="", notes="keep")
    api(
        lambda p: dict(
            SearchResultItems=[item(1, TravelRequirement=[{"Code": "1"}]), item(2, TravelCode=8)]
        )
    )
    result = workflow.discover(s, sector="Federal")
    assert result["count"] == 1 and not result["errors"]
    with Session() as db:
        a, b = [r.body for r in rows(db, "job")]
    assert a["travel"] == "76% or greater"
    assert (b["travel"], b["series"], b["country"], b["notes"]) == (
        "Occasional travel",
        "2210",
        "United States",
        "keep",
    )


def test_travel_missing_lookup(api):
    def response(p):
        if p["Fields"] == "Full":
            return dict(SearchResultItems=[item(1), item(2), item(3)])
        ids = {"5": ["1"], "0": ["2"]}.get(p["TravelPercentage"], [])
        return dict(SearchResultItems=[dict(MatchedObjectId=k) for k in ids])

    api(response)
    assert [j.travel for j in feeds.fetch("USAJOBS 2210")] == ["50% or less", "Not required", ""]


def test_repeated_page_is_reported(api):
    api(lambda p: dict(SearchResultItems=[item(1, TravelCode=7)], SearchResultCountAll=2))
    with pytest.raises(feeds.IncompleteSearch) as exc:
        feeds.fetch("USAJOBS 2210")
    assert len(exc.value.jobs) == 1


def test_series_menu_queries(monkeypatch):
    calls = []
    monkeypatch.setattr(workflow, "fetch", lambda line, keyword: calls.append(line) or [])
    s = Settings().model_dump()
    workflow.discover(s, sector="Federal")
    assert calls == ["USAJOBS 2210"]
    calls.clear()
    workflow.discover(s, sector="Federal", series="all")
    assert calls == ["USAJOBS " + k for k in IT_SERIES]
