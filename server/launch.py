"""Local launcher. The stop signal only affects this project's running server."""

import os
import subprocess
import sys
import threading
import time
import webbrowser
from pathlib import Path

import uvicorn

from .db import HOME

signal = HOME / ".stop"


def monitor(server):
    while not server.started and not server.should_exit:
        time.sleep(0.2)
    if server.should_exit:
        return
    url = "http://localhost:3000"
    if os.environ.get("JOBFORGE_OPEN", "1") == "1":
        firefox = next(
            (
                Path(os.environ[key]) / "Mozilla Firefox" / "firefox.exe"
                for key in ["ProgramFiles", "ProgramFiles(x86)", "LOCALAPPDATA"]
                if key in os.environ
                and (Path(os.environ[key]) / "Mozilla Firefox" / "firefox.exe").exists()
            ),
            None,
        )
        if firefox:
            subprocess.Popen([str(firefox), url])
        else:
            webbrowser.open(url)
    while not server.should_exit:
        if signal.exists():
            signal.unlink(missing_ok=True)
            server.should_exit = True
            break
        time.sleep(0.4)


if __name__ == "__main__":
    if "stop" in sys.argv:
        signal.touch()
    else:
        os.environ.pop("JOBFORGE_DEMO", None)
        os.environ.pop("JOBFORGE_PREVIEW", None)
        signal.unlink(missing_ok=True)
        server = uvicorn.Server(
            uvicorn.Config("server.main:app", host="127.0.0.1", port=3000, access_log=False)
        )
        threading.Thread(target=monitor, args=(server,), daemon=True).start()
        server.run()
