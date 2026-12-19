# Simulate a 1.37 desktop upgrade in a disposable store. No user database,
# credentials, external pages or subscription services participate.
import os
import subprocess
import sys

from fastapi.testclient import TestClient

from server import aggregators, main, workflow
from server.db import Session, add, latest


def test_upgrade_retains_work_and_restores_original_ids(tmp_path):
    subprocess.run(
        [
            sys.executable,
            "-c",
            """
from alembic import command, config
from server import catalog, job_management, main
from server.db import Session, add, migrate, rows, ROOT
from server.jobs import Job, ingest
from fastapi.testclient import TestClient
import io, zipfile, json
command.upgrade(config.Config(str(ROOT / "alembic.ini")), "003")
keep={}
archive={}
with Session.begin() as db:
    def insert(**extra):
        base=Job(source='Adzuna', title='IT support',company='Fixture',description='Summary')
        r,_=ingest(db,base,[])
        r.body={**r.body, **extra}
        keep[r.id]=r.public()
        return r.id
    for values in [
        {"fullDescription":True}, {"saved":True}, {"notes":"keep"}, {"history":[{"status":"Applied"}]},
        {"status":"Ready for review"}, {"manualFields":["title"]}, {"manualEntry":True},
        {"status":"Shortlisted"}, {"applied":"2026-11-01"}, {"submitted":{"report":1}},
        {"drafts":{"Resume":{"text":"keep"}}},{"original":{"company":"Other"}},
        {"prepareRequested":True},{"answers":[1]}, {"source":"JSearch · Example"},
        {"followup":"2026-12-31"},{"copies":[{"source":"Lever"}]}]:
        insert(**values)
    for kind in ("revision","answer"):
        ident=insert()
        add(db,kind,{"job":ident})
    insert()
    add(db,"activity",{"message":"Individual posting added"})
    for data in ({},{"employerCheck":{"state":"retry"}},{"copies":[{"source":"Adzuna"}]}):
        ident=insert(**data)
        archive[ident]=keep.pop(ident)
    before=catalog.current(db)
migrate()
migrate()
with Session() as db:
    assert {r.id:r.public() for r in rows(db,"job")}==keep
    assert {r.id:r.public() for r in rows(db,"retired_adzuna")}==archive
    changes=catalog.page(db,before,catalog.current(db))
    assert set(changes["removed"])==set(archive)
    assert not changes["jobs"]
    cursor=changes["after"]
client=TestClient(main.app,base_url="http://localhost:3000")
client.get("/")
client.headers["X-JobForge"]="1"
with zipfile.ZipFile(io.BytesIO(client.get("/api/backup").content)) as backup:
    assert len(json.loads(backup.read("retired_adzuna.json")))==len(archive)
assert client.post("/api/job-management/restore-legacy").is_success
migrate()
with Session() as db:
    assert {r.id:r.public() for r in rows(db,"job")}=={**keep,**archive}
    assert {j["id"] for j in catalog.page(db,cursor,catalog.current(db))["jobs"]}==set(archive)
    assert not list(rows(db,"retired_adzuna"))
    assert not [r for r in job_management.removable(db,rows(db,"job")) if r.body["source"]=="Adzuna"]
""",
        ],
        check=True,
        env=dict(os.environ, JOBFORGE_DATA=str(tmp_path)),
    )


def test_legacy_preferences_cannot_trigger_a_search(monkeypatch):
    def unexpected(*args, **kwargs):
        raise AssertionError("A retired service was contacted")

    monkeypatch.setattr(aggregators.httpx, "get", unexpected)
    monkeypatch.setattr(aggregators.keyring, "get_password", unexpected)
    with Session.begin() as db:
        add(
            db,
            "settings",
            dict(
                Adzuna=True,
                AdzunaExpanded=True,
                AdzunaCost=8,
                scheduleApis=True,
                autoFeeds=True,
                boards="",
                JSearchDaily=300,
            ),
        )
        add(db, "usage_JSearch", {"fixture": 7})
        add(db, "search_fixture", {"cursor": "next"})
        s = workflow.settings(db)
        assert not any(k.startswith("Adzuna") for k in s)
        assert s["JSearchDaily"] == 300
    assert workflow.discover(s, sector="Private", scheduled=True)["count"] == 0
    c = TestClient(main.app, base_url="http://localhost:3000")
    c.get("/")
    c.headers["X-JobForge"] = "1"
    assert "Adzuna" not in c.get("/api/providers").json()
    assert "Adzuna" not in c.get("/api/source-analytics").json()["usage"]
    assert c.get("/api/search/budget?name=Adzuna").status_code == 422
    assert c.post("/api/providers/Adzuna/test").status_code == 422
    assert c.post("/api/settings", json={"Adzuna": True}).status_code == 422
    assert not c.post("/api/job-management/enrich").is_success
    assert not c.get("/api/job-management/descriptions").is_success
    assert c.post("/api/search?sector=Private").status_code == 422
    assert not c.get("/api/state").json()["jobs"]
    with Session() as db:
        assert latest(db, "usage_JSearch") == {"fixture": 7}
        assert latest(db, "search_fixture") == {"cursor": "next"}
        assert not latest(db, "usage_Adzuna")
