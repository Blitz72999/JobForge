# Check local suggestions against quoted evidence. Review alone must leave the saved profile
# unchanged, including on error.
import json

import httpx
import pytest
from fastapi.testclient import TestClient

from server import ai
from server.main import app

PATH = "/api/profile/skill-review"


@pytest.fixture
def client():
    with TestClient(app, base_url="http://localhost:3000") as c:
        c.get("/")
        c.headers["X-JobForge"] = "1"
        yield c


def test_review_uses_local_evidence_and_never_saves(client, monkeypatch):
    line = "Resolved user incidents and documented the root cause."
    profile = dict(
        name="Ignored",
        email="private@example.invalid",
        roles=[dict(employer="Fixture", description=line)],
        experience=line,
        projects="Built a segmented network for testing.",
        skills="Help Desk",
    )
    assert client.post(PATH, json=profile).status_code == 422
    del profile["name"], profile["email"]
    assert client.post(PATH, json=profile).status_code == 422
    assert client.post("/api/settings", json={"model": "local"}).is_success
    assert client.post(PATH, json={}).status_code == 422
    calls = []

    def post(self, url, *, json):
        calls.append(url)
        assert url == ai.HOST + "chat"
        assert "private@example" not in str(json)
        assert "Help Desk" not in json["messages"][1]["content"]

        def item(skill, ids):
            return dict(skill=skill, evidence=ids, explanation="Documents solutions for users.")

        return httpx.Response(
            200,
            request=httpx.Request("POST", url),
            json={
                "message": {
                    "content": encode(
                        dict(
                            suggestions=[
                                item("Problem Solving", [0]),
                                item("Problem Solving", [1]),
                                item("Help Desk", [0]),
                                item("Secret clearance", [1]),
                                item("Customer Service", [9]),
                                item("Oral Communication", [-1]),
                            ]
                        )
                    )
                }
            },
        )

    encode = json.dumps
    monkeypatch.setattr(ai, "check_local", lambda client, model: calls.append(model))
    original = httpx.Client.post
    monkeypatch.setattr(
        httpx.Client,
        "post",
        lambda self, url, *args, **kwargs: (
            post(self, url, **kwargs)
            if url.startswith(ai.HOST)
            else original(self, url, *args, **kwargs)
        ),
    )
    answer = client.post(PATH, json=profile).json()
    assert calls == ["local", ai.HOST + "chat"], answer
    assert answer["reviewed"] == answer["total"] == 2
    assert [x["skill"] for x in answer["suggestions"]] == ["Problem Solving"]
    assert answer["suggestions"][0]["evidence"] == [dict(source="Fixture", text=line)]
    assert not client.get("/api/state").json()["profiles"]


def test_review_fails_closed(client, monkeypatch):
    client.post("/api/settings", json={"model": "local"})

    def unavailable(*args):
        raise ValueError("Remote model refused")

    monkeypatch.setattr(ai, "check_local", unavailable)
    assert (
        client.post(
            PATH, json=dict(experience="Resolved technical issues for clients.")
        ).status_code
        == 503
    )
    assert not ai.progress["active"] and not ai.progress["waiting"]
