# Simulate first launch and retries with a local model runner. Preserve a user's existing model
# choice.
from unittest.mock import Mock

import httpx
import pytest

from server import ai
from server import local_setup as setup
from server.db import Session, add, latest


@pytest.fixture
def local(monkeypatch):
    detected = []
    monkeypatch.delenv("JOBFORGE_OLLAMA", raising=False)
    monkeypatch.setattr(ai, "models", lambda: detected.copy())
    monkeypatch.setattr(ai, "install", Mock(side_effect=lambda model, **kw: detected.append(model)))
    monkeypatch.setattr(ai, "check_local", Mock())
    return detected


def test_first_launch(local):
    setup.main()
    assert local == [setup.DEFAULT]
    with Session.begin() as db:
        saved = latest(db, "settings")
        assert saved["model"] == setup.DEFAULT and saved["context"] == 4096
        assert latest(db, "ollama_setup")
    setup.main()
    assert ai.check_local.call_count == 2 and ai.install.call_count == 1
    local.clear()
    setup.main()
    assert ai.install.call_count == 1
    with Session.begin() as db:
        add(db, "settings", dict(saved, model=""))
    setup.main()
    assert ai.install.call_count == 1 and ai.check_local.call_count == 2


def test_reuse_and_custom_selection(local):
    local.append("qwen2.5:3b")
    with Session.begin() as db:
        add(db, "settings", dict(model=local[0], context=8192))
    setup.main()
    ai.install.assert_not_called()
    assert ai.check_local.call_args.args[1] == local[0]
    with Session.begin() as db:
        assert latest(db, "settings") == dict(model=local[0], context=8192)


def test_download_failure_and_retry(monkeypatch, local):
    monkeypatch.setenv("JOBFORGE_OLLAMA", "0")
    setup.main()
    ai.install.assert_not_called()
    monkeypatch.delenv("JOBFORGE_OLLAMA")
    with monkeypatch.context() as m:
        m.setattr(ai, "install", Mock(side_effect=ValueError("Interrupted")))
        setup.main()
    with Session.begin() as db:
        assert not latest(db, "settings") and not latest(db, "ollama_setup")
    setup.main()
    assert local == [setup.DEFAULT]


def test_start_when_stopped(monkeypatch, local):
    popen = Mock()
    exe = "C:/Programs/Ollama/ollama.exe"
    monkeypatch.setattr(setup, "executable", lambda: exe)
    monkeypatch.setattr(setup.subprocess, "Popen", popen)
    monkeypatch.setattr(
        ai, "models", Mock(side_effect=[httpx.ConnectError("Offline"), [setup.DEFAULT]])
    )
    setup.main()
    assert popen.call_args.args[0] == [exe, "serve"]
    env = popen.call_args.kwargs["env"]
    assert env["OLLAMA_HOST"] == "127.0.0.1:11434" and env["OLLAMA_NO_CLOUD"] == "1"
    ai.install.assert_not_called()
    ai.check_local.assert_called_once()


def test_decline_install(monkeypatch, local):
    monkeypatch.setattr(setup, "executable", lambda: None)
    monkeypatch.setattr(setup.shutil, "which", lambda _: "winget.exe")
    monkeypatch.setattr(ai, "models", Mock(side_effect=httpx.ConnectError("Offline")))
    monkeypatch.setattr("builtins.input", lambda _: "n")
    run = Mock()
    monkeypatch.setattr(setup.subprocess, "run", run)
    setup.main()
    run.assert_not_called()
    ai.install.assert_not_called()


def test_install_and_start_with_winget(monkeypatch, local):
    exe = "C:/Programs/Ollama/ollama.exe"
    monkeypatch.setattr(setup, "executable", Mock(side_effect=[None, exe]))
    monkeypatch.setattr(setup.shutil, "which", lambda _: "winget.exe")
    monkeypatch.setattr(ai, "models", Mock(side_effect=[httpx.ConnectError("Offline"), []]))
    monkeypatch.setattr("builtins.input", lambda _: "Y")
    run, popen = Mock(), Mock()
    monkeypatch.setattr(setup.subprocess, "run", run)
    monkeypatch.setattr(setup.subprocess, "Popen", popen)
    setup.main()
    assert run.call_args.args[0] == [
        "winget.exe",
        "install",
        "--id",
        "Ollama.Ollama",
        "--exact",
        "--source",
        "winget",
    ]
    assert popen.call_args.args[0] == [exe, "serve"]
    assert local == [setup.DEFAULT]


def test_runtime_restarts_stopped_service_without_install(monkeypatch):
    # Simulate the gap between Windows sign-in and a later studio request.
    monkeypatch.setattr(ai, "recovery_enabled", lambda: True)
    monkeypatch.setattr(
        ai,
        "models",
        Mock(side_effect=[httpx.ConnectError("down"), httpx.ConnectError("down"), [setup.DEFAULT]]),
    )
    monkeypatch.setattr(setup, "executable", lambda: "ollama.exe")
    spawn = Mock()
    monkeypatch.setattr(setup.subprocess, "Popen", spawn)
    client = Mock()
    client.post.return_value.raise_for_status.return_value.json.return_value = {}
    ai.check_local(client, setup.DEFAULT)
    assert spawn.call_args.args[0] == ["ollama.exe", "serve"]
    assert spawn.call_args.kwargs["env"]["OLLAMA_NO_CLOUD"] == "1"
    client.post.assert_called_once_with(ai.HOST + "show", json={"model": setup.DEFAULT})


def test_runtime_respects_no_auto_start(monkeypatch):
    monkeypatch.setenv("JOBFORGE_OLLAMA", "0")
    monkeypatch.setattr(ai, "models", Mock(side_effect=httpx.ConnectError("down")))
    monkeypatch.setattr(setup, "start_service", Mock())
    with pytest.raises(httpx.ConnectError):
        ai.ready_models()
    setup.start_service.assert_not_called()
