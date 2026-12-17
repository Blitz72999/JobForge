# Prepare the standalone browser distribution from an empty database. This script runs during
# packaging, outside normal desktop startup.
"""Build the browser workspace using an empty temporary database."""

import json
import os
import sys
from pathlib import Path
from tempfile import TemporaryDirectory


# Point the server at a temporary data directory before importing it. Export default settings
# only after checking that user collections are empty.
def main(output):
    with TemporaryDirectory() as folder:
        os.environ.update(JOBFORGE_DATA=folder, JOBFORGE_DEMO="0")
        os.environ.pop("JOBFORGE_PREVIEW", None)
        from server.db import HOME, Session, migrate
        from server.main import state

        assert HOME == Path(folder).resolve()
        migrate()
        with Session.begin() as db:
            workspace = state(db)
        assert not any(
            workspace[k]
            for k in ("jobs", "profiles", "activity", "answers", "paired", "files", "demo")
        )
        output.mkdir(parents=True, exist_ok=True)
        (output / "workspace.json").write_text(
            json.dumps(workspace, separators=(",", ":")), encoding="utf8"
        )


if __name__ == "__main__":
    main(Path(sys.argv[1]))
