# Common entry point for the batch file, Start menu and Windows sign-in shortcut. The
# foreground launch opens a browser and background mode keeps the tray available.
"""Windowless local server. One launcher per workspace, with a Windows tray menu."""

import os
import subprocess
import sys
import threading
import webbrowser
from pathlib import Path

from . import dependencies, desktop
from .paths import HOME

signal = HOME / ".stop"
reopen = HOME / ".open"
url = "http://localhost:3000"


def open_browser():
    firefox = next(
        (
            Path(os.environ[key]) / "Mozilla Firefox" / "firefox.exe"
            for key in ["ProgramFiles", "ProgramFiles(x86)", "LOCALAPPDATA"]
            if key in os.environ
            and (Path(os.environ[key]) / "Mozilla Firefox" / "firefox.exe").exists()
        ),
        None,
    )
    try:
        if firefox:
            subprocess.Popen([str(firefox), url])
            return
    except OSError:
        pass
    try:
        if webbrowser.open(url):
            return
    except (OSError, webbrowser.Error):
        pass
    desktop.message("JobForge is running. Open http://localhost:3000 in your browser.")


# Own the lock for the lifetime of the server. A second launch requests the existing instance
# instead of binding another listener.
def claim(handle):
    """The OS releases this lock even if the previous launcher crashed."""
    if os.name == "nt":
        import msvcrt

        handle.seek(0)
        msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1)
    else:
        import fcntl

        fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)


# Wait for Uvicorn readiness before opening a tab. Relay stop and reopen signals while the
# server thread handles requests.
def monitor(server, stopping, finished, show):
    while not server.started:
        if finished.wait(0.1):
            return
    icon = None
    if os.name == "nt":
        try:
            icon = desktop.tray(open_browser, stopping)
            tray_thread = threading.Thread(target=desktop.run_tray, args=(icon,), daemon=True)
            tray_thread.start()
        except Exception:
            icon = None
            desktop.message("Tray unavailable. Open http://localhost:3000 to manage JobForge.")
    try:
        if show:
            open_browser()
        while not finished.is_set():
            if signal.exists():
                signal.unlink(missing_ok=True)
                stopping.set()
            if stopping.is_set() or server.should_exit:
                stopping.set()
                server.should_exit = True
                if icon:
                    icon.title = "JobForge is finishing active work"
                finished.wait()
                break
            if reopen.exists():
                reopen.unlink(missing_ok=True)
                open_browser()
            stopping.wait(0.3)
    finally:
        if icon:
            icon.stop()
            tray_thread.join(timeout=1)


# Handle stop requests before starting work. Once the lock is held, check packages, prepare the
# local service and load the FastAPI app.
def main(args):
    if "stop" in args:
        signal.touch()
        return
    show = "--background" not in args and os.environ.get("JOBFORGE_OPEN", "1") == "1"
    with (HOME / ".launcher.lock").open("a+b") as handle:
        try:
            claim(handle)
        except (PermissionError, BlockingIOError):
            if show:
                reopen.touch()
            return
        os.environ.pop("JOBFORGE_DEMO", None)
        os.environ.pop("JOBFORGE_PREVIEW", None)
        signal.unlink(missing_ok=True)
        reopen.unlink(missing_ok=True)
        if os.name == "nt":
            try:
                dependencies.sync()
            except (OSError, subprocess.SubprocessError):
                desktop.message(
                    "JobForge could not update its Python packages. Check your connection and "
                    "restart JobForge to retry. For details see .venv\\dependency-update.log."
                )
                return
        import uvicorn

        if os.name == "nt" and "--prepared" not in args:
            from . import local_setup

            local_setup.main(interactive=False)
        from .main import app

        stopping = threading.Event()
        finished = threading.Event()
        if os.name == "nt":
            app.state.desktop_stop = stopping
        config = uvicorn.Config(app, host="127.0.0.1", port=3000, access_log=False, log_config=None)
        server = uvicorn.Server(config)
        watcher = threading.Thread(
            target=monitor, args=(server, stopping, finished, show), daemon=True
        )
        watcher.start()
        try:
            server.run()
        finally:
            finished.set()
            watcher.join(timeout=2)


if __name__ == "__main__":
    # pythonw has no console streams. Keep library diagnostics off the desktop.
    if sys.stdout is None:
        sys.stdout = open(os.devnull, "w")
    if sys.stderr is None:
        sys.stderr = open(os.devnull, "w")
    try:
        main(sys.argv[1:])
    except (Exception, SystemExit) as exc:
        if os.name != "nt":
            raise
        desktop.message(
            f"JobForge could not start ({type(exc).__name__}). Check that port 3000 is available and run SETUP_JOBFORGE.ps1 to repair setup."
        )
        sys.exit(1)
