"""Standard-library paths shared by setup, the desktop launcher and the server."""

import os
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
HOME = Path(os.getenv("JOBFORGE_DATA", ROOT / "data")).resolve()
HOME.mkdir(parents=True, exist_ok=True, mode=0o700)
