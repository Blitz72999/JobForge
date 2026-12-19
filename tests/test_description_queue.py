# Exercise public parsing, conservative matching and durable background state
# with synthetic pages. No real employer or paid search service is contacted.
import json
from threading import Event
from types import SimpleNamespace

import httpx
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
        ("Capital One", "/Capital_One/job/Newark-NJ/IT-Manager_R432"),
        ("Mastercard", "/CorporateCareers/job/Newark-NJ/IT-Manager_R432"),
        ("Walmart", "/WalmartExternal/job/Newark-NJ/IT-Manager_R432"),
        ("Boeing", "/EXTERNAL_CAREERS/job/Newark-NJ/IT-Manager_R432"),
        ("RTX", "/REC_RTX_External_Career_Site/job/Newark-NJ/IT-Manager_R432"),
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
        raise httpx.ReadTimeout("Transient failure")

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


def test_discover_verify_and_reuse_board(monkeypatch):
    from server import public_sources as sources
    from server import workflow
    from server.db import latest
    from server.jobs import Settings

    with Session.begin() as db:
        first = seed(db, "Acme")
        first.body = dict(
            first.body,
            url="https://www.adzuna.com/jobs/land/ad/1234?key=private",
            requisition="1234",
        )
        other = seed(db, "Acme", "Dallas, TX")
        other.body = dict(
            other.body, source="JSearch", url="https://jobs.lever.co/acme/456?secret=private"
        )
    requested = []

    def read(host, path):
        requested.append((host, path))
        return json.dumps(
            [
                dict(
                    text="IT Manager",
                    id="5678",
                    descriptionPlain=LONG,
                    categories={"location": "Newark, NJ"},
                    hostedUrl="https://jobs.lever.co/acme/5678",
                )
            ]
        )

    queue.batch(SimpleNamespace(read=read), Event())
    assert requested == [("api.lever.co", "/v0/postings/acme?mode=json")]
    with Session() as db:
        assert next(queue.jobs(db)).body["fullDescription"]
        assert latest(db, sources.DIRECTORY) == {"acme": "Lever acme"}
        assert queue.summary(db)["checked"] == 1
    calls = []
    monkeypatch.setattr(workflow, "fetch", lambda line, keyword: calls.append(line) or [])
    workflow.discover(Settings(boards="").model_dump(), sector="Private")
    assert calls == ["Lever acme"]
    for link in (
        "https://jobs.lever.co.evil.org/acme/id",
        "https://jobs.lever.co/../id",
        "http://jobs.lever.co/acme/id",
        "https://jobs.lever.co/acme%2Fother/123",
    ):
        assert not sources.board(link)


def test_public_job_schema_and_robots():
    from server import public_sources as sources

    with Session.begin() as db:
        row = seed(db, "Acme")
        row.body = dict(
            row.body, url="https://www.adzuna.com/land/ad/12345?v=private", requisition="12345"
        )

    def read(host, path, *args):
        assert host == "www.adzuna.com"
        if path == "/robots.txt":
            return "User-agent: *\nAllow: /"
        assert path == "/details/12345"
        item = {
            "@type": "JobPosting",
            "title": "IT Manager",
            "hiringOrganization": {"name": "Acme"},
            "jobLocation": {
                "address": {
                    "addressCountry": "US",
                    "addressLocality": "Newark",
                    "addressRegion": "NJ",
                }
            },
            "description": LONG,
        }
        return '<script type="application/ld+json">' + json.dumps({"@graph": [item]}) + "</script>"

    queue.batch(SimpleNamespace(read=read), Event())
    with Session() as db:
        ad = next(queue.jobs(db)).body
        assert (
            ad["description"] == LONG
            and ad["enrichment"]["url"] == "https://www.adzuna.com/details/12345"
        )

    def denied(host, path):
        assert path == "/robots.txt"
        return "User-agent: *\nDisallow: /"

    with pytest.raises(queue.stats.Restricted):
        sources.structured(SimpleNamespace(read=denied), ad, "/details/12345")


def test_window_switches_and_manual_retry(monkeypatch):
    monkeypatch.setattr(queue, "HOURLY", 1)
    with Session.begin() as db:
        seed(db)
        seed(db, location="Boston, MA")
        queue.control(db, "public")
        assert queue.summary(db)["counts"]["unsupported"] == 2
        queue.control(db, "public")
    pages = SimpleNamespace(lookup=lambda ad: (None, "No result", []))
    queue.batch(pages, Event())
    queue.batch(pages, Event())
    with Session.begin() as db:
        assert queue.summary(db)["checked"] == 1
        row = next(queue.jobs(db))
        row.body = dict(row.body, employerCheck={"attempts": 3, "after": 0})
        assert "Requeued 1" in queue.control(db, "retry")
        assert queue.summary(db)["counts"]["waiting"] == 2


def test_redirect_identifies_board_without_opening_target():
    import httpx

    from server import public_sources

    with Session.begin() as db:
        row = seed(db, "Acme")
        row.body = dict(row.body, url="https://www.adzuna.com/details/1234", requisition="1234")

    def read(host, path, *args):
        if path == "/robots.txt":
            return "User-agent: *\nAllow: /"
        if path == "/details/1234":
            httpx.Response(
                302,
                request=httpx.Request("GET", "https://www.adzuna.com" + path),
                headers={"location": "https://job-boards.greenhouse.io/acme/jobs/123?secret=value"},
            ).raise_for_status()
        assert host == "boards-api.greenhouse.io"
        if path == "/v1/boards/acme/jobs":
            return json.dumps(
                {"jobs": [{"id": 456, "title": "Accountant"}, {"id": 123, "title": "IT Manager"}]}
            )
        assert path == "/v1/boards/acme/jobs/123"
        return json.dumps(
            dict(
                id=123,
                title="IT Manager",
                company_name="Acme",
                location={"name": "Newark, NJ"},
                content=LONG,
                absolute_url="https://job-boards.greenhouse.io/acme/jobs/123",
            )
        )

    queue.batch(SimpleNamespace(read=read), Event())
    with Session() as db:
        job = next(queue.jobs(db)).body
        assert job["fullDescription"] and "secret" not in str(job)
        assert public_sources.board(job["enrichment"]["url"]) == "Greenhouse acme"


def test_board_preferences_persist_and_pause_discovery():
    from server import public_sources, workflow
    from server.db import add

    with Session.begin() as db:
        add(db, public_sources.DIRECTORY, {"acme": "Ashby acme"})
        assert workflow.discovered_boards(db) == ["Ashby acme"]
        for action in ("local", "discover", "pause", "resume"):
            queue.control(db, action)
    with Session() as db:
        assert not workflow.discovered_boards(db)
        assert not queue.summary(db)["switches"]["local"]


@pytest.mark.parametrize("provider", ["SmartRecruiters", "Ashby"])
def test_public_board_details(provider):
    from server import public_sources

    with Session.begin() as db:
        ad = seed(db, "Acme").body

    def read(host, path):
        if provider == "Ashby":
            assert host == "api.ashbyhq.com"
            return json.dumps(
                {
                    "jobs": [
                        dict(
                            title="IT Manager",
                            location="Newark, NJ",
                            descriptionPlain=LONG,
                            jobUrl="https://jobs.ashbyhq.com/acme/345",
                            publishedAt="2026-12-16",
                        )
                    ]
                }
            )
        assert host == "api.smartrecruiters.com"
        if path.endswith("/345"):
            return json.dumps(
                {"id": "345", "jobAd": {"sections": {"jobDescription": {"text": LONG}}}}
            )
        return json.dumps(
            {
                "content": [
                    dict(
                        id="345",
                        name="IT Manager",
                        company={"name": "Acme"},
                        location={"fullLocation": "Newark, NJ"},
                        releasedDate="2026-12-16",
                    )
                ]
            }
        )

    items = public_sources.inventory(SimpleNamespace(read=read), provider + " acme", ad)
    assert len(items) == 1 and "Qualifications" in items[0]["description"]


def test_configurable_limit_and_rolling_usage():
    # Simulate an upgrade with earlier reservations. Neither editing the
    # limit nor changing other controls should grant a fresh hour.
    import time

    from server.db import add

    with Session.begin() as db:
        add(db, queue.PREF, {"paused": True, "discover": False})
        add(db, "description_window", {"times": [time.time() - 3601, time.time(), time.time()]})
    path = "/api/job-management/descriptions"
    with TestClient(main.app, base_url="http://localhost:3000") as client:
        client.get("/")
        client.headers["X-JobForge"] = "1"
        assert client.get(path).json()["limit"] == 360
        assert queue.cadence(360) == 120
        assert queue.cadence(1000) == 43.2
        for invalid in (0, -1, 1.5, True, 1001):
            assert client.post(path + "/limit", json={"limit": invalid}).status_code == 422
        assert client.post(path + "/limit", json={"limit": 1}).is_success
        saved = client.get(path).json()
        assert saved["paused"] and not saved["switches"]["discover"]
        assert saved["limit"] == 1 and saved["checked"] == 2
        client.post(path + "/resume", json={}).raise_for_status()
    with Session.begin() as db:
        seed(db)
        assert queue.summary(db)["limit"] == 1
    calls = []
    pages = SimpleNamespace(lookup=lambda job: (calls.append(job), "Missing", []))
    queue.batch(pages, Event())
    assert not calls
    with Session.begin() as db:
        queue.set_limit(db, queue.CheckLimit(limit=3))
    queue.batch(pages, Event())
    with Session() as db:
        assert len(calls) == 1 and queue.summary(db)["checked"] == 3


@pytest.mark.parametrize(
    "code,state",
    [(403, "restricted"), (404, "missing"), (410, "missing"), (429, "retry"), (503, "retry")],
)
def test_failure_categories_and_retry_after(code, state):
    import time

    with Session.begin() as db:
        seed(db)

    def reject(job):
        httpx.Response(
            code,
            headers={"Retry-After": "7200"},
            request=httpx.Request("GET", "https://example.org/?secret=private"),
        ).raise_for_status()

    pages = SimpleNamespace(lookup=reject)
    queue.batch(pages, Event())
    queue.batch(pages, Event())
    with Session() as db:
        summary = queue.summary(db)
        assert summary["counts"] == {state: 1}
        assert summary["performance"]["Employer websites"] == {"checked": 1, "enriched": 0}
        detail = queue.issues(db, state, "", 1)["items"][0]
        assert "private" not in str(detail)
        assert detail["attempts"] == 1 and str(code) in detail["reason"]
        assert detail["reason"] in summary["reasons"]
        if state == "retry":
            assert detail["after"] > time.time() + 7100
        else:
            assert detail["after"] is None


def test_diagnostics_history_paging_and_date():
    import time
    from email.utils import formatdate

    assert (
        queue.stats.cooldown(
            httpx.Response(
                429, headers={"Retry-After": formatdate(time.time() + 8100, usegmt=True)}
            )
        )
        > 8000
    )
    with Session.begin() as db:
        for i in range(26):
            r = seed(db, location=f"City {i}, NJ")
            r.body = dict(
                r.body,
                employerCheck={
                    "attempts": 1,
                    "reason": "Public job data was unavailable or unreadable.",
                    "after": time.time() + 3600,
                },
            )
    with TestClient(main.app, base_url="http://localhost:3000") as client:
        client.get("/")
        client.headers["X-JobForge"] = "1"
        route = "/api/job-management/description-issues"
        first = client.get(route, params={"state": "retry"}).json()
        assert first["total"] == 26 and len(first["items"]) == 25
        reason = first["items"][0]["reason"]
        assert "unavailable" in reason
        assert len(client.get(route, params={"reason": reason, "page": 2}).json()["items"]) == 1


def test_missing_text_and_cooldown_do_not_repeat():
    with Session.begin() as db:
        seed(db)
        seed(db, location="Boston, MA")

    def lookup(job):
        if job["location"].startswith("Boston"):
            raise queue.stats.CoolingDown(1200)
        return None, "No matching title in the public employer index.", []

    for _ in range(2):
        queue.batch(SimpleNamespace(lookup=lookup), Event())
    with Session() as db:
        results = queue.summary(db)
        assert results["counts"] == {"waitingSource": 1, "deferred": 1}
        assert queue.issues(db, "deferred", "", 1)["items"][0]["attempts"] == 0
        assert results["performance"]["Employer websites"]["checked"] == 1


def test_backlog_skips_blocked_host_and_reaches_ready_employer(monkeypatch):
    import time

    monkeypatch.setattr(queue, "BATCH", 1)
    with Session.begin() as db:
        for n in range(4):
            row = seed(db, "Example")
            row.body = dict(row.body, url=f"https://www.adzuna.com/details/{1100 + n}")
        seed(db)
    queue.remember_block("www.adzuna.com", time.time() + 3600, "HTTP 403")
    result = dict(description=LONG, url="https://careers.leidos.com/job/example")
    queue.batch(SimpleNamespace(lookup=lambda ad: (result, "", [])), Event())
    with Session() as db:
        report = queue.summary(db)
        assert report["onlyPublic"] == 4
        assert report["checked"] == 1
        assert report["counts"] == {"complete": 1, "deferred": 4}
        health = {r["host"]: r for r in report["health"]}
        assert health["www.adzuna.com"]["reason"] == "HTTP 403"
        assert health["careers.leidos.com"]["success"]
        assert all(
            r["attempts"] == 0 and r["after"] > time.time()
            for r in queue.issues(db, "deferred", "", 1)["items"]
        )


def test_independent_board_after_employer_denial(monkeypatch):
    from server import public_sources as sources
    from server.db import add

    with Session.begin() as db:
        seed(db)
        add(db, sources.DIRECTORY, {"leidos": "Lever leidos"})

    def denied(ad):
        raise queue.stats.Restricted()

    def response(client, line, job):
        assert line == "Lever leidos"
        return [
            dict(
                board=line,
                description=LONG,
                locations=["Newark, NJ"],
                url="https://jobs.lever.co/leidos/456",
            )
        ]

    monkeypatch.setattr(sources, "inventory", response)
    queue.batch(SimpleNamespace(lookup=denied), Event())
    with Session() as db:
        assert next(queue.jobs(db)).body["fullDescription"]
        assert queue.summary(db)["performance"]["Lever"]["enriched"] == 1


def test_verified_copies_use_one_lookup():
    from datetime import date

    with Session.begin() as db:
        for n in range(2):
            row = seed(db)
            row.body = dict(
                row.body,
                posted=date.today().isoformat(),
                description="Req ID: A999. " + SHORT,
                url=f"https://www.adzuna.com/details/{1234 + n}",
            )
    calls = []

    def get(job):
        calls.append(job)
        return (
            dict(url="https://careers.leidos.com/job/999", description=LONG, requisition="A999"),
            "",
            [],
        )

    queue.batch(SimpleNamespace(lookup=get), Event())
    with Session() as db:
        assert len(calls) == 1
        assert queue.summary(db)["counts"] == {"complete": 2}
        assert queue.summary(db)["checked"] == 1


def test_discovery_hints_follow_switches():
    from server import public_sources as sources

    assert (
        sources.board("https://boards.greenhouse.io/embed/job_app?for=example&token=123")
        == "Greenhouse example"
    )
    assert not sources.board("https://boards.greenhouse.io/embed/job_app?for=../bad&token=123")
    with Session.begin() as db:
        assert queue.config_for(db)["directory"]["cloudflare"] == ["Greenhouse cloudflare"]
        queue.control(db, "discover")
        assert "cloudflare" not in queue.config_for(db)["directory"]


def test_missing_posting_does_not_retire_another_copy():
    from datetime import date

    with Session.begin() as db:
        for n in range(2):
            row = seed(db, "Example")
            row.body = dict(
                row.body,
                posted=date.today().isoformat(),
                description="Req ID: A999. " + SHORT,
                url=f"https://www.adzuna.com/details/{1234 + n}",
            )

    def read(host, path, *args):
        if path == "/robots.txt":
            return "User-agent: *\nAllow: /"
        httpx.Response(
            404, request=httpx.Request("GET", "https://www.adzuna.com" + path)
        ).raise_for_status()

    queue.batch(SimpleNamespace(read=read), Event())
    with Session() as db:
        assert queue.summary(db)["counts"] == {"missing": 1, "waiting": 1}


def test_two_cooldowns_keep_independent_board_available():
    # Reproduce simultaneous Adzuna and Greenhouse cooldowns. Only an
    # employer mapped to Lever can use its independent capacity.
    now = queue.time.time()
    with Session.begin() as db:
        row = seed(db, "Cloudflare")
        row.body = dict(
            row.body,
            url="https://www.adzuna.com/details/12345",
            employerCheck=dict(
                state="deferred",
                source=queue.stats.PUBLIC,
                after=now + 2940,
                boards=["Greenhouse cloudflare"],
            ),
        )
        seed(db, "Palantir")
    gh = "boards-api.greenhouse.io"
    ad = "www.adzuna.com"
    queue.remember_block(ad, now + 2940, "HTTP 403")
    queue.remember_block(gh, now + 1320, "Network or response error")
    with Session() as db:
        health = {x["host"]: x for x in queue.summary(db)["health"]}
        assert queue.summary(db)["onlyPublic"] == 0
        assert health[gh]["cooling"] == health[ad]["cooling"] == 1
        assert health["api.lever.co"]["ready"] == 1
        cloud = next(row for row in queue.jobs(db) if row.body["company"] == "Cloudflare")
        assert queue.status(cloud, queue.config_for(db), now + 1321) == "waiting"
    requested = []
    queue.batch(SimpleNamespace(read=lambda host, path: requested.append(host) or "[]"), Event())
    assert requested == ["api.lever.co"]


def test_shortest_site_cooldown_wins():
    # The first board can be blocked longer than the public fallback.
    def blocked(host, *args):
        raise queue.stats.CoolingDown(120 if host == "www.adzuna.com" else 600)

    with Session.begin() as db:
        job = dict(seed(db, "Cloudflare").body, url="https://www.adzuna.com/details/23456")
        with pytest.raises(queue.stats.CoolingDown) as exc:
            queue.public_sources.lookup(
                SimpleNamespace(read=blocked), job, queue.config_for(db), []
            )
        assert exc.value.remaining == 120


def test_secondary_board_link_is_available_during_public_block():
    from server.aggregators import convert

    # Never keep tracking parameters from additional application choices.
    with Session.begin() as db:
        ad = seed(db, "Acme")
        j = convert(
            "JSearch",
            dict(
                job_title="IT Support",
                employer_name="Acme",
                job_apply_link="https://example.org/job",
                apply_options=[dict(apply_link="https://jobs.lever.co/acme/123?secret=private")],
            ),
        )
        row = ingest(db, j, [])[0]
        assert row.body["url"] == "https://example.org/job" and "private" not in str(row.body)
        config = queue.config_for(db)
        assert ("api.lever.co", "Lever", "Lever acme") in list(
            queue.public_sources.routes(ad.body, config)
        )


def test_large_response_diagnostic(monkeypatch):
    from contextlib import contextmanager

    @contextmanager
    def stream(*args, **kwargs):
        yield SimpleNamespace(raise_for_status=lambda: None, iter_bytes=lambda: [b"x" * 5000001])

    monkeypatch.setattr(pages.httpx, "stream", stream)
    reasons = []
    client = pages.PublicPages(lambda _: False, lambda host, until, reason: reasons.append(reason))
    with pytest.raises(ValueError):
        client.read("boards-api.greenhouse.io", "/path")
    assert reasons == ["Response exceeded 5 MB"]


def test_disable_only_adzuna_website():
    # Turning off the restricted domain keeps the employer's own route
    # available and releases website-only records from their old cooldown.
    import time

    from server import public_sources

    with Session.begin() as db:
        for company in ("Example", "Leidos"):
            row = seed(db, company)
            row.body = dict(
                row.body,
                url="https://www.adzuna.com/details/1200",
                employerCheck=dict(state="deferred", after=time.time() + 3600),
            )
        queue.control(db, "adzuna_pages")
    with Session.begin() as db:
        config = queue.config_for(db)
        assert config["public"] and config["boards_enabled"] and config["local"]
        results = {r.body["company"]: r for r in rows(db, "job")}
        assert queue.status(results["Example"], config, time.time()) == "unsupported"
        assert not list(public_sources.routes(results["Example"].body, config))
        assert [x[0] for x in public_sources.routes(results["Leidos"].body, config)] == [
            "careers.leidos.com"
        ]
        queue.control(db, "adzuna_pages")
        assert list(public_sources.routes(results["Example"].body, queue.config_for(db)))
