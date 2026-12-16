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


def start_service():
    try:
        return ai.models()
    except httpx.ConnectError:
        pass
    exe = executable()
    env = dict(os.environ, OLLAMA_HOST="127.0.0.1:11434", OLLAMA_NO_CLOUD="1")
    if not exe:
        winget = shutil.which("winget.exe")
        if winget and input(
            "Install Ollama with Windows Package Manager? [y/N] "
        ).lower().strip() in ("y", "yes"):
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


def prepare():
    with Session() as db:
        selected = settings(db)["model"]
        first = not latest(db, "ollama_setup")
    if not first and not selected:
        return
    model = selected or DEFAULT
    available = start_service()
    if model not in available:
        if not first or model not in ai.PRESETS:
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


def main():
    if os.getenv("JOBFORGE_OLLAMA") == "0":
        return
    try:
        migrate()
        prepare()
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
        print("if needed, then restart JobForge or use AI Model Settings.")


if __name__ == "__main__":
    main()
