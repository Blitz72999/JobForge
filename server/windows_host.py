# Builds the windowless desktop executable from JobForge.cs using the installed Windows
# toolchain.
"""Build the per-installation Windows GUI host without requiring a developer SDK."""

import ctypes
import os
import subprocess
import sys
import tempfile
from pathlib import Path

from .desktop import ROOT, mark


def python_dll():
    path = ctypes.create_unicode_buffer(32768)
    size = ctypes.windll.kernel32.GetModuleFileNameW(
        ctypes.c_void_p(sys.dllhandle), path, len(path)
    )
    if not size or size >= len(path):
        raise OSError("Cannot locate the Python runtime")
    return Path(path.value)


# Embed the current Python DLL path and icon, compile into the virtual environment and probe
# the executable before setup uses it in shortcuts.
def build(root, compiler, runtime, target):
    env = root / ".venv"
    host = env / "Scripts" / "JobForge.exe"
    template = Path(__file__).with_name("JobForge.cs").read_text(encoding="utf8")
    icon = env / "JobForge.ico"
    mark().save(icon, sizes=[(16, 16), (24, 24), (32, 32), (48, 48), (64, 64)])
    with tempfile.TemporaryDirectory(dir=env) as tmp:
        source = Path(tmp) / "JobForge.cs"
        source.write_text(template.replace("__PYTHON_DLL__", str(runtime)), encoding="utf-8-sig")
        subprocess.run(
            [
                str(compiler),
                "/nologo",
                "/target:winexe",
                "/platform:" + target,
                "/win32icon:" + str(icon),
                "/out:" + str(host),
                str(source),
            ],
            check=True,
        )
    # Test this installation's DLL, virtual environment and app imports before
    # replacing any shortcuts. Never start the listener during the check.
    subprocess.run([str(host), "--check"], cwd=root, check=True, timeout=60)


if __name__ == "__main__":
    compiler = Path(os.environ["WINDIR"]) / "Microsoft.NET/Framework/v4.0.30319/csc.exe"
    build(ROOT, compiler, python_dll(), "x86" if sys.maxsize <= 2**32 else "anycpu")
