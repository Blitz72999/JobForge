# Check the startup dependency fingerprint. Unchanged installs can skip work and failed
# upgrades must remain retryable.
"""Exercise the bootstrap before the app's Python dependencies are available."""

import os
import re
import subprocess
import sys
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from server import dependencies, launch


def test_update_skips_unchanged_and_retries_failed_install(tmp_path, monkeypatch):
    env = tmp_path / ".venv"
    env.mkdir()
    manifest = tmp_path / "requirements.txt"
    manifest.write_bytes(b"example==1\n")
    install = Mock()
    monkeypatch.setattr(subprocess, "run", install)
    monkeypatch.setattr(subprocess, "CREATE_NO_WINDOW", 123, raising=False)
    assert dependencies.sync(tmp_path)
    command = install.call_args.args[0]
    assert command[0] == str(env / "Scripts" / "python.exe")
    assert command[-2:] == ["-r", str(manifest)]
    assert install.call_args.kwargs["creationflags"] == 123
    assert install.call_args.kwargs["check"]
    manifest.write_bytes(b"example==1\r\n")
    assert not dependencies.sync(tmp_path)
    install.assert_called_once()
    manifest.write_bytes(b"example==2\n")
    install.side_effect = subprocess.CalledProcessError(1, command)
    with pytest.raises(subprocess.CalledProcessError):
        dependencies.sync(tmp_path)
    assert not (env / "requirements.sha256").exists()
    install.side_effect = None
    assert dependencies.sync(tmp_path)
    assert not dependencies.sync(tmp_path)
    assert install.call_count == 3
    assert dependencies.sync(tmp_path, force=True)
    assert not dependencies.sync(tmp_path)


@pytest.mark.parametrize("args", [[], ["--background"], ["--prepared"]])
def test_launcher_checks_updates_before_app_imports(tmp_path, monkeypatch, args):
    monkeypatch.setattr(launch, "HOME", tmp_path)
    monkeypatch.setattr(launch, "os", SimpleNamespace(name="nt", environ={}))
    monkeypatch.setattr(launch, "claim", lambda f: None)
    update = Mock(side_effect=OSError())
    monkeypatch.setattr(dependencies, "sync", update)
    message = Mock()
    monkeypatch.setattr(launch.desktop, "message", message)
    launch.main(args)
    update.assert_called_once_with()
    assert "retry" in message.call_args.args[0]


def test_launcher_imports_without_site_packages(tmp_path):
    subprocess.run(
        [sys.executable, "-S", "-c", "import server.launch"],
        check=True,
        env=dict(os.environ, JOBFORGE_DATA=str(tmp_path), PYTHONPATH=""),
    )


def test_windows_checkout_has_built_interface():
    root = Path(__file__).resolve().parents[1]
    setup = (root / "SETUP_JOBFORGE.ps1").read_text()
    assert "npm.cmd" not in setup
    assert setup.index("-m server.dependencies") < setup.index("-m alembic upgrade head")
    bundle = root / "web/dist"
    html = (bundle / "index.html").read_text()
    assets = re.findall(r'(?:src|href)="/([^"]+)"', html)
    assert any(name.endswith(".js") for name in assets)
    assert any(name.endswith(".css") for name in assets)
    assert all((bundle / name).is_file() for name in assets)
