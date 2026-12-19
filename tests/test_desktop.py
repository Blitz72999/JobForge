# Test shortcut management and desktop controls with substitutes for the host. Browser-only
# sessions must respect the launcher boundary.
"""Windowless startup, desktop-only controls, and orderly shutdown using local fixtures."""

import sys
import threading
import time
from types import SimpleNamespace
from unittest.mock import Mock

import httpx
import pytest
import uvicorn
from fastapi.testclient import TestClient

from server import ai, desktop, launch, local_setup, main
from server.db import Session, add, latest


@pytest.fixture
def shortcuts(tmp_path, monkeypatch):
    link = tmp_path / "JobForge (background).lnk"
    template = tmp_path / "background.lnk"
    template.write_bytes(b"template")
    monkeypatch.setattr(desktop, "startup_link", lambda: link)
    monkeypatch.setattr(desktop, "TEMPLATE", template)
    monkeypatch.setattr(desktop, "OPT_OUT", tmp_path / ".no-windows-startup")
    return link


def test_shortcut_install_upgrade_opt_out(shortcuts, tmp_path, monkeypatch):
    monkeypatch.setattr(desktop, "ROOT", tmp_path)
    (tmp_path / ".venv").mkdir()
    assert not desktop.enabled()
    desktop.install()
    assert (tmp_path / ".venv" / "JobForge.ico").is_file()
    assert desktop.enabled() and shortcuts.read_bytes() == b"template"
    desktop.TEMPLATE.write_bytes(b"upgraded")
    desktop.set_startup(True)
    assert shortcuts.read_bytes() == b"upgraded"
    desktop.TEMPLATE.unlink()
    with pytest.raises(OSError):
        desktop.set_startup(True)
    assert shortcuts.read_bytes() == b"upgraded"
    desktop.set_startup(False)
    desktop.install()
    assert desktop.OPT_OUT.exists() and not desktop.enabled()


def test_desktop_controls(shortcuts, monkeypatch):
    stopping = threading.Event()
    monkeypatch.setattr(main.app.state, "desktop_stop", stopping, raising=False)
    with TestClient(main.app, base_url="http://localhost:3000") as c:
        c.get("/")
        assert c.post("/api/desktop/stop").status_code == 403
        c.headers["X-JobForge"] = "1"
        assert (
            c.post("/api/desktop/stop", headers={"Origin": "https://example.org"}).status_code
            == 403
        )
        for env in ("DEMO", "PREVIEW"):
            with monkeypatch.context() as patch:
                patch.setattr(main, env, True if env == "DEMO" else "preview")
                assert c.get("/api/state").json()["desktop"] is None
                assert c.post("/api/desktop/stop").status_code == 403
                assert c.post("/api/desktop/startup", json={"enabled": True}).status_code == 403
        assert not stopping.is_set()
        for flag in (True, False):
            assert c.post("/api/desktop/startup", json={"enabled": flag}).is_success
            assert c.get("/api/state").json()["desktop"]["startup"] is flag
        assert c.post("/api/desktop/stop").status_code == 202
        assert stopping.is_set()


def test_no_desktop_actions_without_launcher():
    with TestClient(main.app, base_url="http://localhost:3000") as c:
        c.get("/")
        c.headers["X-JobForge"] = "1"
        assert c.get("/api/state").json()["desktop"] is None
        assert c.post("/api/desktop/stop").status_code == 403
        assert c.post("/api/desktop/startup", json={"enabled": True}).status_code == 403


def test_silent_start_never_installs(monkeypatch):
    monkeypatch.setattr(local_setup, "executable", lambda: None)
    monkeypatch.setattr(local_setup.shutil, "which", lambda exe: "winget.exe")
    monkeypatch.setattr(ai, "models", Mock(side_effect=httpx.ConnectError("offline")))
    monkeypatch.setattr("builtins.input", lambda *_: pytest.fail("unexpected terminal prompt"))
    monkeypatch.setattr(ai, "install", lambda *_: pytest.fail("unexpected download"))
    local_setup.main(interactive=False)
    monkeypatch.setattr(ai, "models", lambda: [])
    local_setup.main(interactive=False)


def test_tray_open_and_confirm_stop(monkeypatch):
    def item(label, action, **kwargs):
        return SimpleNamespace(label=label, action=action, **kwargs)

    menu = SimpleNamespace(
        Icon=lambda name, icon, title, items: items,
        Menu=lambda *items: items,
        MenuItem=item,
    )
    monkeypatch.setitem(sys.modules, "pystray", menu)
    monkeypatch.setattr(desktop, "message", Mock(side_effect=AssertionError("modal tray dialog")))
    stopping = threading.Event()
    show = Mock()
    open_item, stop = desktop.tray(show, stopping)
    assert open_item.default and stop.enabled(None)
    open_item.action()
    # Opening the submenu and dismissing it must never trigger shutdown.
    cancel, confirm = stop.action
    assert cancel.label.startswith("No") and cancel.action is None
    assert not stopping.is_set()
    open_item.action()
    assert confirm.label.startswith("Yes")
    confirm.action()
    assert stopping.is_set() and not stop.enabled(None)
    open_item.action()
    assert show.call_count == 2
    desktop.message.assert_not_called()


def test_batch_stop_does_not_require_tray_confirmation(tmp_path, monkeypatch):
    monkeypatch.setattr(launch, "signal", tmp_path / ".stop")
    monkeypatch.setattr(launch, "reopen", tmp_path / ".open")
    monkeypatch.setattr(launch, "os", SimpleNamespace(name="posix"))
    server = SimpleNamespace(started=True, should_exit=False)
    stopping = threading.Event()
    finished = threading.Event()
    launch.main(["stop"])
    watcher = threading.Thread(target=launch.monitor, args=(server, stopping, finished, False))
    watcher.start()
    try:
        assert stopping.wait(3)
        assert not launch.signal.exists()
    finally:
        finished.set()
        watcher.join(2)
    assert server.should_exit and not watcher.is_alive()


def test_windows_uses_default_http_handler(tmp_path, monkeypatch):
    # Simulate Firefox being installed alongside a different default browser.
    # The launcher should only pass the local URL to the Windows shell.
    firefox = tmp_path / "Mozilla Firefox" / "firefox.exe"
    firefox.parent.mkdir()
    firefox.touch()
    shell = Mock()
    monkeypatch.setattr(
        launch,
        "os",
        SimpleNamespace(name="nt", environ={"ProgramFiles": str(tmp_path)}, startfile=shell),
    )
    monkeypatch.setattr(launch, "subprocess", SimpleNamespace(Popen=Mock()))
    monkeypatch.setattr(launch.webbrowser, "open", Mock())
    monkeypatch.setattr(desktop, "message", Mock())
    launch.open_browser()
    shell.assert_called_once_with("http://localhost:3000")
    launch.subprocess.Popen.assert_not_called()
    launch.webbrowser.open.assert_not_called()
    desktop.message.assert_not_called()

    # A missing HTTP association should leave the server available.
    shell.side_effect = OSError("No registered handler")
    launch.open_browser()
    assert launch.url in desktop.message.call_args.args[0]
    launch.webbrowser.open.assert_not_called()


def test_non_windows_default_browser(monkeypatch):
    monkeypatch.setattr(launch, "os", SimpleNamespace(name="posix"))
    monkeypatch.setattr(launch.webbrowser, "open", Mock(return_value=True))
    monkeypatch.setattr(desktop, "message", Mock())
    launch.open_browser()
    launch.webbrowser.open.assert_called_once_with(launch.url)
    desktop.message.assert_not_called()


def test_reopen_existing_instance(tmp_path, monkeypatch):
    opened = tmp_path / ".open"
    monkeypatch.setattr(launch, "HOME", tmp_path)
    monkeypatch.setattr(launch, "reopen", opened)
    monkeypatch.setenv("JOBFORGE_OPEN", "1")
    with (tmp_path / ".launcher.lock").open("a+b") as handle:
        launch.claim(handle)
        launch.main(["--background"])
        assert not opened.exists()
        launch.main([])
        assert opened.exists()


def test_real_server_drains_scheduled_work(tmp_path, monkeypatch):
    # Real Uvicorn on a local ephemeral port. Stand in only for the native shell
    # and scheduled fetch to exercise a database commit during shutdown.
    stopping = threading.Event()
    finishing = threading.Event()
    complete = threading.Event()
    opened = threading.Event()
    server = uvicorn.Server(uvicorn.Config(main.app, host="127.0.0.1", port=0, log_config=None))
    monkeypatch.setattr(main.app.state, "desktop_stop", stopping, raising=False)
    monkeypatch.setattr(desktop, "enabled", lambda: False)
    monkeypatch.setattr(launch, "signal", tmp_path / ".stop")
    monkeypatch.setattr(launch, "reopen", tmp_path / ".open")
    monkeypatch.setattr(launch, "open_browser", opened.set)

    def scheduler(stop):
        def work():
            if stop.wait(10):
                finishing.set()
                if complete.wait(10):
                    with Session.begin() as db:
                        add(db, "test_commit", {"saved": True})

        thread = threading.Thread(target=work)
        thread.start()
        return thread

    monkeypatch.setattr(main, "start_scheduler", scheduler)
    finished = threading.Event()
    watcher = threading.Thread(target=launch.monitor, args=(server, stopping, finished, False))
    runner = threading.Thread(target=server.run)
    watcher.start()
    runner.start()
    try:
        for _ in range(150):
            if server.started:
                break
            time.sleep(0.03)
        assert server.started and not opened.is_set()
        launch.reopen.touch()
        assert opened.wait(3)
        port = server.servers[0].sockets[0].getsockname()[1]
        with httpx.Client(
            base_url=f"http://127.0.0.1:{port}",
            headers={"Host": "localhost:3000", "X-JobForge": "1"},
            trust_env=False,
        ) as client:
            client.get("/").raise_for_status()
            assert client.post("/api/desktop/stop", json={}).json() == {"stopping": True}
        assert finishing.wait(3)
        runner.join(0.5)
        assert runner.is_alive()
    finally:
        stopping.set()
        complete.set()
        runner.join(5)
        finished.set()
        watcher.join(2)
    assert not runner.is_alive() and not watcher.is_alive()
    with Session() as db:
        assert latest(db, "test_commit") == {"saved": True}


def test_windows_host_builds_and_verifies_before_shortcuts(tmp_path, monkeypatch):
    from pathlib import Path

    from server import windows_host

    folder = tmp_path / "Job Forge"
    (folder / ".venv/Scripts").mkdir(parents=True)
    calls = []

    def invoke(cmd, check, **options):
        assert check
        calls.append(cmd)
        if len(calls) == 1:
            source = Path(cmd[-1]).read_text(encoding="utf-8-sig")
            assert r'@"C:\Program Files\Python\python312.dll"' in source
            assert 'AssemblyTitle("JobForge")' in source and "Py_Main(args.Length, args)" in source
            assert "/target:winexe" in cmd and "/platform:anycpu" in cmd
        else:
            assert cmd == [str(folder / ".venv/Scripts/JobForge.exe"), "--check"]
            assert options["cwd"] == folder

    monkeypatch.setattr(windows_host.subprocess, "run", invoke)
    windows_host.build(folder, "csc.exe", r"C:\Program Files\Python\python312.dll", "anycpu")
    assert len(calls) == 2
    setup = (windows_host.ROOT / "SETUP_JOBFORGE.ps1").read_text()
    assert setup.index("-m server.windows_host") < setup.index("function New-JobForgeShortcut")
    assert '("$LaunchArgs --background".Trim())' in setup
    assert "JobForge.exe" in (windows_host.ROOT / "START_JOBFORGE.bat").read_text()
