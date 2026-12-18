# Follow the desktop HTTP contract across profile, job and application actions, including
# extension pairing and package preparation.
from fastapi.testclient import TestClient

from server.main import app


def test_lifecycle():
    with TestClient(app, base_url="http://localhost:3000") as c:
        assert c.get("/api/state").status_code == 403
        c.headers["X-JobForge"] = "1"
        assert c.get("/api/state").status_code == 403
        c.get("/")
        assert c.get("/api/state", headers={"Origin": "https://bad.site"}).status_code == 403
        assert c.get("/api/ext/profile").status_code == 403
        p = c.post("/api/import", files={"file": ("resume.txt", b"Test User\nSkills: DNS")}).json()
        assert c.post("/api/profile", json=dict(p, verified=True)).is_success
        j = dict(company="Example", title="Test", skills="DNS")
        path = "/api/jobs/" + str(c.post("/api/jobs", json=j).json())
        assert c.post("/api/jobs", json=j).status_code == 409
        assert c.post(path + "/generate", json={}).is_success
        assert c.get(path + "/export?kind=Resume&fmt=pdf").content.startswith(b"%PDF")
        for status in ["Ready for review", "Applied", "Interviewing"]:
            assert c.post(path, json={"status": status}).is_success
        assert c.post(path, json={"status": "Applied"}).status_code == 409
        j = c.get("/api/state").json()["jobs"][0]
        assert j["submitted"]["drafts"] and j["applied"]
        assert c.get("/api/backup").content.startswith(b"PK")
        assert c.delete("/api/data?confirm=DELETE").is_success
        assert not c.get("/api/state").json()["jobs"]


def test_pair_review_and_prepare():
    with TestClient(app, base_url="http://localhost:3000") as c:
        c.get("/")
        c.headers["X-JobForge"] = "1"
        auth = {"Authorization": "Bearer " + c.post("/api/pair").json()}
        assert c.get("/api/ext/profile", headers=auth).status_code == 403
        c.post("/api/settings", json={"autonomy": "Advanced assisted"})
        c.post(
            "/api/profile",
            json={"name": "Test", "verified": True, "clearance": "sensitive", "skills": "DNS"},
        )
        fields = c.get("/api/ext/profile", headers=auth).json()["fields"]
        assert "clearance" not in fields and fields["name"] == "Test"
        j = {"title": "IT", "company": "Test", "description": "Original"}
        id = c.post("/api/ext/import", headers=auth, json=j).json()
        assert c.post(f"/api/jobs/{id}/correct", json=dict(j, description="Edited")).is_success
        assert c.post(f"/api/jobs/{id}/prepare").is_success
        job = c.get("/api/state").json()["jobs"][0]
        assert job["original"]["description"] == "Original" and len(job["drafts"]) == 2
        c.post("/api/pair?revoke=true")
        assert c.get("/api/ext/profile", headers=auth).status_code == 403


def test_tailor_from_selected_post_and_shortlist():
    with TestClient(app, base_url="http://localhost:3000") as c:
        c.get("/")
        c.headers["X-JobForge"] = "1"
        auth = {"Authorization": "Bearer " + c.post("/api/pair").json()}
        text = b"Test User\nExperience\n- Managed Linux endpoints with PowerShell and Office 365."
        profile = c.post("/api/import", files={"file": ("a.txt", text)}).json()
        assert "Microsoft 365" in profile["skills"]
        c.post("/api/profile", json=dict(profile, verified=True)).raise_for_status()
        j = {
            "company": "Fixture Agency",
            "title": "IT Specialist",
            "sector": "Federal",
            "description": "Series 2210. GS-11. Linux and Kubernetes required. Full-time. Permanent. Travel up to 25%. Telework eligible. Relocation not authorized. Closes 12/31/2099. Announcement number ABC123.",
        }
        opened = c.post("/api/ext/open", headers=auth, json=j).json()
        assert (
            opened["created"]
            and not c.post("/api/ext/open", headers=auth, json=j).json()["created"]
        )
        other = c.post("/api/jobs", json=dict(j, company="Industry", sector="Private")).json()
        expired = c.post("/api/jobs", json=dict(j, company="Closed", deadline="2001-01-01")).json()
        path = "/api/jobs/" + str(opened["id"])
        assert c.post("/api/shortlist", json={"ids": [opened["id"], other, expired]}).json() == 1
        c.post(path + "/prepare?replace=true").raise_for_status()
        posts = {x["company"]: x for x in c.get("/api/state").json()["jobs"]}
        post = posts["Fixture Agency"]
        assert post["saved"] and not posts["Industry"]["federal"] and not posts["Closed"]["saved"]
        assert post["deadline"] == "2099-12-31" and post["travel"] == "25%"
        assert post["series"] == "2210" and post["grade"] == "GS-11"
        assert post["report"]["transferable"] == ["Linux"] and post["report"]["skillGaps"] == [
            "Kubernetes"
        ]
        assert set(post["drafts"]) == {"Federal resume", "Cover letter"}
        for d in post["drafts"].values():
            assert "Kubernetes" not in d["text"] and "Linux" in d["text"]
            assert "Model2Vec" in d["method"] and "ABC123" in d["text"]
            assert d["checks"] and not d["approved"]


def test_manual_package_and_answers():
    with TestClient(app, base_url="http://localhost:3000") as c:
        c.get("/")
        c.headers["X-JobForge"] = "1"
        c.post("/api/settings", json={"autonomy": "Manual"}).raise_for_status()
        job = c.post(
            "/api/jobs",
            json=dict(title="IT Specialist", company="Fixture", description="Linux administration"),
        ).json()
        path = f"/api/jobs/{job}"
        assert c.post(path + "/prepare").status_code == 409
        c.post(
            "/api/profile",
            json=dict(
                name="Taylor Example",
                experience="- Managed Linux servers for 25 users.",
                verified=True,
            ),
        ).raise_for_status()
        c.post(path + "/generate", json={}).raise_for_status()
        c.post(
            path + "/revision", json=dict(kind="Resume", text="Reviewed edit", approved=True)
        ).raise_for_status()
        c.post(path + "/prepare").raise_for_status()

        def current():
            return c.get("/api/state").json()["jobs"][0]

        assert current()["drafts"]["Resume"]["text"] == "Reviewed edit"
        assert current()["drafts"]["Resume"]["approved"]
        c.post(path + "/prepare?replace=true&mode=Aggressive").raise_for_status()
        drafts = current()["drafts"]
        assert current()["status"] == "Ready for review"
        assert set(drafts) == {"Resume", "Cover letter"}
        assert len({d["profileId"] for d in drafts.values()}) == 1
        assert all(d["mode"] == "Aggressive" and not d["approved"] for d in drafts.values())
        assert (
            "Fixture" in drafts["Cover letter"]["text"]
            and "Fixture" not in drafts["Resume"]["text"]
        )
        q = dict(job=job, question="Describe your Linux experience.")
        assert c.post("/api/propose", json=q).json() == "Managed Linux servers for 25 users."
        c.post("/api/answers", json=dict(q, answer="Reviewed response")).raise_for_status()
        assert c.post("/api/propose", json=q).json() == "Reviewed response"
        assert (
            c.post("/api/propose", json=dict(job=job, question="Do you have a clearance?")).json()
            == ""
        )


def test_extension_application_context_and_review():
    with TestClient(app, base_url="http://localhost:3000") as c:
        c.get("/")
        c.headers["X-JobForge"] = "1"
        auth = {"Authorization": "Bearer " + c.post("/api/pair").json()}
        assert c.get("/api/ext/jobs", headers=auth).status_code == 403
        c.post("/api/settings", json={"autonomy": "Advanced assisted"}).raise_for_status()
        text = "Test User\nExperience\nSupport | Test Org | 2020-01 - 2023-07\n- Supported DNS.\nEducation\nTest School | BS | Computing"
        p = c.post("/api/import", files={"file": ("resume.txt", text.encode())}).json()
        assert p["roles"][0]["employer"] == "Test Org" and p["schools"][0]["degree"] == "BS"
        c.post("/api/profile", json=dict(p, verified=True)).raise_for_status()
        job = c.post(
            "/api/jobs", json=dict(company="Employer", title="Analyst", description="Support DNS")
        ).json()
        c.post(f"/api/jobs/{job}/prepare").raise_for_status()
        path = f"/api/ext/document/{job}?kind=Resume"
        assert c.get(path, headers=auth).status_code == 409
        c.post(
            f"/api/jobs/{job}/revision",
            json=dict(kind="Resume", text="Reviewed resume", approved=True),
        ).raise_for_status()
        assert c.get(path, headers=auth).content.startswith(b"%PDF")
        assert c.get("/api/ext/jobs", headers=auth).json()[0]["documents"] == ["Resume"]
        q = dict(question="Why this job?", job=job, answer="I enjoy support.")
        q2 = dict(question="What are your strengths?", job=job, answer="DNS")
        assert (
            c.post(
                "/api/ext/review", headers=auth, json=dict(items=[q, dict(q2, characters=2)])
            ).status_code
            == 422
        )
        assert not c.get("/api/state").json()["answers"]
        assert c.post("/api/ext/review", headers=auth, json=dict(items=[q, q2])).json() == 2
        assert len(c.get(f"/api/ext/profile?job={job}", headers=auth).json()["answers"]) == 2
        assert not c.get("/api/ext/profile", headers=auth).json()["answers"]
        assert (
            c.post(
                "/api/ext/screen", headers=auth, json=dict(question=q["question"], job=job)
            ).json()["method"]
            == "Approved answer"
        )


def test_activity_history():
    from server.db import Session, audit

    with Session.begin() as db:
        for i in range(227):
            audit(db, f"Summary {i}")
        audit(db, "Job imported from USAJOBS")
    with TestClient(app, base_url="http://localhost:3000") as client:
        assert client.get("/api/activity").status_code == 403
        client.get("/")
        client.headers["X-JobForge"] = "1"
        first = client.get("/api/activity").json()
        assert first["total"] == 227 and len(first["items"]) == 25
        assert first["items"][0]["message"] == "Summary 226"
        with Session.begin() as db:
            audit(db, "Recently finished search")
        second = client.get("/api/activity", params={"page": 2, "through": first["through"]}).json()
        assert second["items"][0]["message"] == "Summary 201"
        last = client.get("/api/activity", params={"page": 10, "through": first["through"]}).json()
        assert [a["message"] for a in last["items"]] == ["Summary 1", "Summary 0"]
        all_rows = client.get("/api/activity?imports=true").json()
        assert all_rows["total"] == 229
        assert all_rows["items"][1]["message"] == "Job imported from USAJOBS"
        assert client.get("/api/activity?page=0").status_code == 422


def test_document_history_metadata_and_archived_text():
    with TestClient(app, base_url="http://localhost:3000") as c:
        c.get("/")
        c.headers["X-JobForge"] = "1"
        c.post(
            "/api/profile", json={"name": "Example Test", "skills": "Linux", "verified": True}
        ).raise_for_status()
        job = c.post("/api/jobs", json={"title": "Network Engineer", "company": "Test"}).json()
        base = f"/api/jobs/{job}"
        c.post(base + "/generate", json={}).raise_for_status()
        first = c.get("/api/documents").json()[0]
        assert first["job"] == job and first["kind"] == "Resume" and "text" not in first
        assert first["generatedAt"] == first["updated"]
        old = c.get(f"/api/documents/{first['id']}").json()["text"]
        c.post(
            base + "/revision", json={"text": "Reviewed draft", "approved": True}
        ).raise_for_status()
        c.post(base + "/prepare").raise_for_status()
        details = c.get("/api/documents").json()
        assert len(details) == 3 and details[0]["kind"] == "Cover letter"
        assert details[1]["approved"] and details[1]["generatedAt"] == first["generatedAt"]
        assert c.get(f"/api/documents/{first['id']}").json()["text"] == old
        assert c.get(f"/api/documents/{job}").status_code == 404
        assert c.get("/api/state").json()["jobs"][0]["drafts"]["Resume"]["text"] == "Reviewed draft"
        c.delete("/api/data?confirm=DELETE").raise_for_status()
        assert c.get("/api/documents").json() == []


def test_delete_one_document_at_a_time_preserves_submitted_copy():
    with TestClient(app, base_url="http://localhost:3000") as c:
        c.get("/")
        c.headers["X-JobForge"] = "1"
        c.post(
            "/api/profile", json={"name": "Test", "verified": True, "skills": "Linux"}
        ).raise_for_status()
        job = c.post("/api/jobs", json={"title": "IT Specialist", "company": "Example"}).json()
        base = f"/api/jobs/{job}"
        c.post(base + "/prepare").raise_for_status()

        def documents():
            return c.get("/api/documents").json()

        def read():
            return c.get("/api/state").json()["jobs"][0]

        def remove(version, **override):
            info = {k: version[k] for k in ("job", "kind", "updated")}
            return c.request("DELETE", "/api/documents", json={**info, **override})

        original = next(d for d in documents() if d["kind"] == "Resume")
        c.post(base + "/revision", json={"text": "Second draft"}).raise_for_status()
        second = documents()[0]
        c.post(
            base + "/revision", json={"text": "Reviewed version", "approved": True}
        ).raise_for_status()
        newest = documents()[0]
        c.post(base, json={"status": "Applied"}).raise_for_status()
        before = read()
        assert remove(original).status_code == 409
        assert remove(original, revision=second["id"]).status_code == 409
        assert remove(newest, revision=newest["id"]).status_code == 409
        assert remove(second, revision=second["id"]).is_success
        assert read() == before
        assert remove(newest).is_success
        assert remove(newest).status_code == 409
        after = read()
        assert list(after["drafts"]) == ["Cover letter"]
        assert after["submitted"] == before["submitted"]
        assert after["submitted"]["drafts"]["Resume"]["text"] == "Reviewed version"
        assert after["history"] == before["history"]
        assert {d["id"] for d in documents() if d["kind"] == "Resume"} == {original["id"]}
        assert c.get(base + "/export?kind=Resume&fmt=txt").status_code == 404
        assert c.get(f"/api/documents/{newest['id']}").status_code == 404
        assert c.get(f"/api/documents/{second['id']}").status_code == 404


def test_batch_removal_rolls_back_stale_selections():
    # Mix an archived version and current drafts across two jobs. The last
    # stale timestamp must roll back changes to the first job as well.
    with TestClient(app, base_url="http://localhost:3000") as c:
        c.get("/")
        c.headers["X-JobForge"] = "1"
        c.post(
            "/api/profile", json={"name": "Test", "verified": True, "skills": "Linux"}
        ).raise_for_status()

        def remove(items):
            return c.request("DELETE", "/api/documents", json=items)

        def docs():
            return c.get("/api/documents").json()

        def payload(d):
            return {k: d[k] for k in ("job", "kind", "updated")}

        selection = []
        for company in ("Alpha", "Beta"):
            job = c.post("/api/jobs", json={"title": "IT Specialist", "company": company}).json()
            base = f"/api/jobs/{job}"
            c.post(base + "/prepare").raise_for_status()
            resume = next(d for d in docs() if d["job"] == job and d["kind"] == "Resume")
            if company == "Alpha":
                c.post(base + "/revision", json={"text": "Replacement"}).raise_for_status()
                selection.append(dict(payload(resume), revision=resume["id"]))
                selection.append(payload(docs()[0]))
            else:
                selection.append(payload(resume))
            c.post(base, json={"status": "Applied"}).raise_for_status()
        before = docs()
        assert remove([]).status_code == 422
        assert remove([*selection[:-1], dict(selection[-1], updated="stale")]).status_code == 409
        assert docs() == before
        remove(selection).raise_for_status()
        assert [d["kind"] for d in docs()] == ["Cover letter"] * 2
        for j in c.get("/api/state").json()["jobs"]:
            assert list(j["drafts"]) == ["Cover letter"]
            assert "Resume" in j["submitted"]["drafts"]


def test_bulk_status_is_atomic_and_preserves_application_records():
    # A stale second selection must also roll back the first transition.
    with TestClient(app, base_url="http://localhost:3000") as c:
        c.get("/")
        c.headers["X-JobForge"] = "1"
        c.post(
            "/api/profile", json={"name": "Test", "verified": True, "skills": "Linux"}
        ).raise_for_status()
        for company in ("Alpha", "Beta"):
            job = c.post("/api/jobs", json={"title": "IT Administrator", "company": company}).json()
            c.post(f"/api/jobs/{job}/prepare").raise_for_status()

        def jobs():
            return c.get("/api/state").json()["jobs"]

        def selection():
            return [
                dict(
                    id=j["id"], stamp=j["stamp"], status=j["status"], transitions=len(j["history"])
                )
                for j in jobs()
            ]

        def update(items, status):
            return c.post("/api/job-status", json=dict(jobs=items, status=status))

        original = jobs()
        items = selection()
        assert update([], "Archived").status_code == 422
        assert update(items, "Invalid").status_code == 422
        assert update([items[0], dict(items[1], transitions=0)], "Archived").status_code == 409
        assert jobs() == original
        assert update(items, "Shortlisted").json() == {"changed": 2}
        assert all(j["saved"] for j in jobs())
        assert update(selection(), "Discovered").json() == {"changed": 2}
        assert all(not j["saved"] for j in jobs())
        assert update(selection(), "Applied").json() == {"changed": 2}
        assert update(selection(), "Archived").json() == {"changed": 2}
        assert update(selection(), "Applied").status_code == 409
        for job, before in zip(jobs(), original, strict=True):
            assert job["status"] == "Archived" and job["applied"]
            assert job["submitted"]["drafts"] == job["drafts"] == before["drafts"]
            assert len(job["history"]) == len(before["history"]) + 4


def test_firefox_pairing_preflight_and_rotation():
    # Firefox's OPTIONS carries no key. A successful preflight must never
    # authenticate the next request or open access to desktop-only routes.
    origin = "moz-extension://e9b5c430-60ad-4677-b53c-2b67b017d15b"
    headers = {
        "Origin": origin,
        "Access-Control-Request-Method": "POST",
        "Access-Control-Request-Headers": "authorization,content-type",
    }
    url = "http://localhost:3000"
    path = "/api/ext/status"
    with TestClient(app, base_url=url) as c:
        pre = c.options("/api/ext/open", headers=headers)
        assert pre.status_code == 204
        assert pre.headers["access-control-allow-origin"] == origin
        assert "access-control-allow-credentials" not in pre.headers
        assert "authorization" in pre.headers["access-control-allow-headers"].lower()
        for bad in ("https://example.org", origin + ".example.org", "null"):
            assert c.options(path, headers=dict(headers, Origin=bad)).status_code == 403
        assert c.options("/api/state", headers=headers).status_code == 403
        assert c.get(path, headers={"Origin": origin}).status_code == 403
        c.get("/")
        c.headers["X-JobForge"] = "1"
        auth = {"Origin": origin, "Authorization": "Bearer " + c.post("/api/pair").json()}
        assert c.get(path, headers=auth).json() == {
            "paired": True,
            "autofill": False,
            "verified": False,
        }
        replacement = dict(auth, Authorization="Bearer " + c.post("/api/pair").json())
        stale = c.get(path, headers=auth)
        assert stale.status_code == 403 and stale.headers["access-control-allow-origin"] == origin
        assert (
            c.get(path, headers=dict(replacement, Origin="https://example.org")).status_code == 403
        )
    # Restart the desktop lifespan and reconnect without a desktop session cookie.
    with TestClient(app, base_url=url) as c:
        assert c.get(path, headers=replacement).is_success
        c.get("/")
        c.headers["X-JobForge"] = "1"
        c.post("/api/settings", json={"autonomy": "Advanced assisted"}).raise_for_status()
        assert c.get(path, headers=replacement).json()["autofill"]
        c.post("/api/pair?revoke=true").raise_for_status()
        assert c.get(path, headers=replacement).status_code == 403
