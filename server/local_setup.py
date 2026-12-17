# Prepares the local Ollama service. Setup can interact with the user while the everyday
# launcher passes interactive=False.
"""Prepare local writing before the Windows launcher starts JobForge."""

import os
import shutil
import subprocess
import time
from pathlib import Path

import httpx

from . import ai
from .db import Session, add, latest, migrate
from .workflow import settings

DEFAULT = "qwen2.5:7b"


def executable():
    if home := os.getenv("LOCALAPPDATA"):
        path = Path(home) / "Programs" / "Ollama" / "ollama.exe"
        if path.is_file():
            return str(path)
    return shutil.which("ollama.exe")


# Reuse an available service first. Only interactive setup may offer installation if the
# executable is missing.
def start_service(interactive=True):
    try:
        return ai.models()
    except httpx.ConnectError:
        pass
    exe = executable()
    env = dict(os.environ, OLLAMA_HOST="127.0.0.1:11434", OLLAMA_NO_CLOUD="1")
    if not exe:
        winget = shutil.which("winget.exe")
        if (
            interactive
            and winget
            and input("Install Ollama with Windows Package Manager? [y/N] ").lower().strip()
            in ("y", "yes")
        ):
            subprocess.run(
                [winget, "install", "--id", "Ollama.Ollama", "--exact", "--source", "winget"],
                check=True,
                env=env,
            )
            exe = executable()
        if not exe:
            raise RuntimeError("Ollama missing")
    print("Starting local Ollama...")
    process = subprocess.Popen(
        [exe, "serve"],
        env=env,
        stdin=subprocess.DEVNULL,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
    )
    for _ in range(60):
        try:
            return ai.models()
        except httpx.ConnectError:
            if process.poll() is not None:
                break
            time.sleep(0.5)
    raise RuntimeError("Ollama did not start")


# Check the selected preset against a local Ollama instance before recording readiness.
def prepare(interactive=True):
    with Session() as db:
        selected = settings(db)["model"]
        first = not latest(db, "ollama_setup")
    if not first and not selected:
        return
    model = selected or DEFAULT
    available = start_service(interactive)
    if model not in available:
        if not interactive or not first or model not in ai.PRESETS:
            print("Selected model missing. Check AI Model Settings to install or switch models.")
            return
        size = "4.7" if model == DEFAULT else "1.9"
        print(f"Downloading {model} once (about {size} GB). Keep this window open.")
        ai.install(model, notify=lambda status: print(status, flush=True))
    with httpx.Client(trust_env=False, timeout=15) as client:
        ai.check_local(client, model)
    if first:
        with Session.begin() as db:
            current = settings(db)
            if not current["model"]:
                add(db, "settings", dict(current, model=model, context=4096, temperature=0.2))
            add(db, "ollama_setup", {"complete": True})
    print(f"Local model ready: {model}")


# Consult prior setup state so later launches respect a disabled or changed model.
def main(interactive=True):
    if os.getenv("JOBFORGE_OLLAMA") == "0":
        return
    try:
        migrate()
        prepare(interactive)
    except (
        OSError,
        subprocess.SubprocessError,
        ValueError,
        RuntimeError,
        httpx.HTTPError,
        KeyError,
        TypeError,
        EOFError,
    ) as exc:
        print(f"Local AI setup incomplete ({type(exc).__name__}). Starting JobForge anyway.")
        print(
            "Check space and connectivity. Install Ollama from https://ollama.com/download/windows"
        )
        print("if needed, then use AI Model Settings or rerun setup.")


if __name__ == "__main__":
    main()
