# Exercise public parsing, conservative matching and durable background state
# with synthetic pages. No real employer or paid search service is contacted.
import json
from threading import Event
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

from server import description_queue as queue
from server import employer_pages as pages
from server import main
from server.db import Session, rows
from server.jobs import Job, ingest

SHORT = "Design secure branch networks and support enterprise switches across several campuses. Coordinate service changes and investigate network issues with the local operations team."
LONG = (
    SHORT
    + "\nQualifications:\n5 years of experience with network engineering and hands-on Linux and DNS administration.\nBenefits:\nPaid leave."
)


def seed(db, company="Leidos", location="Newark, NJ"):
    job = Job(
        title="Information Technology Manager",
        source="Adzuna",
        country="US",
        company=company,
        location=location,
        description=SHORT,
        url="https://example.org/short",
    )
    return ingest(db, job, [])[0]


@pytest.mark.parametrize(
    "name,path",
    [
        ("Leidos", "/job/newark/it-manager/46819/321"),
        ("MV Transportation", "/information-technology-manager/job/R123"),
        ("Sedgwick", "/Sedgwick/job/Newark-NJ/IT-Manager_R432"),
    ],
)
def test_public_indexes(monkeypatch, name, path):
    with Session.begin() as db:
        ad = seed(db, name).body
    company = pages.role(ad)[0]
    host, index, _ = pages.SITES[company]
    url = "https://" + host + path
    posting = dict(
        title="IT Manager",
        description=LONG,
        hiringOrganization=dict(name=name),
        jobLocation=dict(
            address=dict(addressLocality="Newark", addressRegion="NJ", addressCountry="US")
        ),
    )
    posting["@type"] = "JobPosting"
    html = '<script type="application/ld+json">' + json.dumps(posting) + "</script>"
    if name == "Leidos":
        html = f'<div class="job-description"><h2 class="job-description__heading">IT Manager</h2><dd class="job-detail-location">Newark, NJ</dd><div class="ats-description">{LONG}</div></div>'
    xml = f'<urlset xmlns="urn:sitemap"><url><loc>{url}</loc></url><url><loc>https://example.org{path}</loc></url></urlset>'
    fixtures = {"/robots.txt": "User-agent: *\nAllow: /", index: xml, path: html}
    if name == "MV Transportation":
        fixtures[index] = f"<index><map><loc>https://{host}/sitemap-abc-en.xml</loc></map></index>"
        fixtures["/sitemap-abc-en.xml"] = xml
    client = pages.PublicPages(lambda d: False)

    def read(origin, target, delay=2):
        assert origin == host
        return fixtures[target]

    monkeypatch.setattr(client, "read", read)
    donor, _, _ = client.lookup(ad)
    assert donor["url"] == url and "Linux" in donor["description"]
    # Same excerpt, different city must be offered for review only.
    donor, _, options = client.lookup(dict(ad, location="Boston, MA"))
    assert not donor and options[0]["url"] == url
    fixtures["/robots.txt"] = "User-agent: *\nDisallow: /"
    with pytest.raises(ValueError):
        client.lookup(ad)


def test_durable_retry_and_protection():
    with Session.begin() as db:
        seed(db)
        seed(db, "Unsupported")
        row = seed(db, location="Boston, MA")
        row.body = dict(row.body, applied="2026-01-01")
    calls = []

    def miss(job):
        calls.append(job)
        return None, "No match", []

    for attempts in range(1, 4):
        queue.batch(SimpleNamespace(lookup=miss), Event())
        queue.batch(SimpleNamespace(lookup=miss), Event())
        assert len(calls) == attempts
        with Session.begin() as db:
            assert queue.summary(db)["counts"] == {
                "protected": 1,
                "unsupported": 1,
                "retry" if attempts < 3 else "unavailable": 1,
            }
            row = next(r for r in queue.jobs(db) if r.body.get("employerCheck"))
            row.body = dict(row.body, employerCheck=dict(row.body["employerCheck"], after=0))
    queue.batch(SimpleNamespace(lookup=miss), Event())
    assert len(calls) == 3


def test_verified_match_and_concurrent_edit():
    with Session.begin() as db:
        row = seed(db)
        row.body = dict(
            row.body, manualFields=["schedule"], schedule="Part-time", drafts={"Resume": "keep"}
        )
        other = seed(db, location="Boston, MA")
        snapshot = other.id, other.stamp, other.body
        other.body = dict(other.body, manualFields=["description"], description="Edited")
    result = {"description": LONG, "url": "https://careers.leidos.com/job/test"}
    assert not queue.commit(snapshot, result, "", [])
    queue.batch(SimpleNamespace(lookup=lambda j: (result, "", [])), Event())
    with Session() as db:
        job, edited = list(queue.jobs(db))
        assert edited.body["description"] == "Edited"
        assert job.body["fullDescription"] and "DNS" in job.body["skills"]
        assert job.body["drafts"] == {"Resume": "keep"} and job.body["schedule"] == "Part-time"
        assert job.body["enrichment"]["excerpt"] == SHORT
        assert len(list(rows(db, "activity"))) == 1


def test_controls_and_group_review():
    with TestClient(main.app, base_url="http://localhost:3000") as client:
        client.get("/")
        client.headers["X-JobForge"] = "1"
        path = "/api/job-management/"
        client.post(path + "descriptions/pause", json={}).raise_for_status()
        assert client.get(path + "descriptions").json()["paused"]
        with Session.begin() as db:
            first = seed(db, "Example").id
            second = seed(db, "Example", "Boston, MA").id
        client.post(path + "descriptions/resume", json={}).raise_for_status()
        groups = path + "description-groups"
        group = client.get(groups).json()[0]
        body = dict(token=group["token"], ids=[first], description=LONG)
        assert (
            client.post(groups, json=dict(body, url="https://example.org/untrusted")).status_code
            == 409
        )
        client.post(groups, json=body).raise_for_status()
        assert client.post(groups, json=dict(body, ids=[second])).status_code == 409
        with Session() as db:
            a, b = list(queue.jobs(db))
            assert a.body["fullDescription"] and b.body["description"] == SHORT


def test_duplicate_employer_alternative_requires_confirmation():
    # Two same-city ads could have different application IDs. The alternative
    # should be available once, with neither description automatically replaced.
    with Session.begin() as db:
        a = seed(db)
        b = seed(db)
        ids = [a.id, b.id]
    item = dict(
        description=LONG,
        url="https://careers.leidos.com/job/example",
        locations=["Newark, NJ"],
        title="IT Manager",
    )
    queue.batch(SimpleNamespace(lookup=lambda job: (item, "", [item])), Event())
    with Session.begin() as db:
        group = queue.review_groups(db)[0]
        assert [j["id"] for j in group["jobs"]] == ids
        assert group["options"] == [item]
        queue.approve(
            db, queue.Approval(token=group["token"], ids=ids, description=LONG, url=item["url"])
        )
        assert all(row.body["enrichment"]["url"] == item["url"] for row in queue.jobs(db))


def test_cache_and_pacing(monkeypatch):
    from contextlib import contextmanager

    calls = []
    waits = []

    @contextmanager
    def stream(method, url, **kwargs):
        assert not kwargs["follow_redirects"]
        calls.append(url)
        yield SimpleNamespace(raise_for_status=lambda: None, iter_bytes=lambda: [b"example"])

    monkeypatch.setattr(pages.httpx, "stream", stream)
    client = pages.PublicPages(lambda n: waits.append(n))
    for path in ["/robots.txt", "/sitemap.xml", "/sitemap.xml"]:
        assert client.read("careers.leidos.com", path) == "example"
    assert len(calls) == 2 and max(waits) > 1
