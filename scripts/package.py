# Build the Windows ZIP from tracked files, including the exact interface committed on main.
# Validate archive paths before distribution.
"""Make the download from tracked source and compiled frontend, excluding private data."""

import subprocess
import zipfile
from pathlib import Path

root = Path(__file__).resolve().parents[1]
out = root / "work/JobForge-Windows.zip"
out.parent.mkdir(exist_ok=True)
tracked = subprocess.check_output(["git", "ls-files", "-z"], cwd=root).decode().split("\0")
assert (root / "web/dist/index.html").exists()
paths = [root / path for path in tracked if path]
bundle = root / "web/dist"
assert {p for p in paths if p.is_relative_to(bundle)} == {
    p for p in bundle.rglob("*") if p.is_file()
}, "Stage the rebuilt web/dist directory before packaging."
with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
    for p in paths:
        name = p.relative_to(root)
        assert not p.is_symlink()
        assert not {".git", "data", ".env", ".venv", "node_modules", "work"} & set(name.parts)
        assert name.suffix not in {".db", ".sqlite", ".log"}
        raw = p.read_bytes()
        if name.suffix in {".bat", ".ps1"}:
            raw = raw.replace(b"\r\n", b"\n").replace(b"\n", b"\r\n")
        z.writestr("JobForge/" + name.as_posix(), raw)
with zipfile.ZipFile(out) as z:
    assert z.testzip() is None
    assert all(
        "JobForge/" + path in z.namelist()
        for path in [
            "web/dist/index.html",
            "extension/manifest.json",
            "extension/background.js",
            "migrations/versions/retire_adzuna.py",
            "server/legacy_fields.py",
            "server/description_quality.py",
            "server/description_rules.json",
            "server/posting_recovery.py",
            "server/launch.py",
            "server/desktop.py",
            "server/local_setup.py",
            "server/master.py",
            "server/resume_style.json",
            "server/fonts/Carlito-Regular.ttf",
            "server/fonts/Carlito-Italic.ttf",
            "server/fonts/Carlito-Bold.ttf",
            "server/fonts/OFL.txt",
            "README.md",
            "START_JOBFORGE.bat",
            "STOP_JOBFORGE.bat",
            "SETUP_JOBFORGE.ps1",
        ]
    )
    print("Validated", len(z.namelist()), "files in", out)
