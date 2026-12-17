# Checks Python requirements before the Windows app imports third-party modules. Store the
# marker inside this installation's virtual environment.
"""Windows dependency bootstrap. Must run before any third-party imports."""

import hashlib
import importlib
import subprocess

from .paths import ROOT


# A matching digest skips pip. Clear the old marker before installation so a failure will
# trigger a retry on the next launch.
def sync(root=ROOT, *, force=False):
    env = root / ".venv"
    manifest = root / "requirements.txt"
    marker = env / "requirements.sha256"
    digest = hashlib.sha256(manifest.read_bytes().replace(b"\r\n", b"\n")).hexdigest()
    if not force and marker.is_file() and marker.read_bytes() == digest.encode():
        return False

    # Even a partial installation can invalidate a previous version's marker.
    marker.unlink(missing_ok=True)
    command = [
        str(env / "Scripts" / "python.exe"),
        "-m",
        "pip",
        "install",
        "--disable-pip-version-check",
        "--no-input",
        "-r",
        str(manifest),
    ]
    if force:
        # Interactive setup shows pip's output in the existing console.
        subprocess.run(command, cwd=root, check=True)
    else:
        with (env / "dependency-update.log").open("wb") as log:
            subprocess.run(
                command,
                cwd=root,
                check=True,
                stdin=subprocess.DEVNULL,
                stdout=log,
                stderr=subprocess.STDOUT,
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
            )
    importlib.invalidate_caches()
    temporary = marker.with_suffix(".tmp")
    temporary.write_bytes(digest.encode())
    temporary.replace(marker)
    return True


if __name__ == "__main__":
    sync(force=True)
