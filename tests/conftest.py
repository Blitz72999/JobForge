# Set up an isolated workspace before tests import the server. Database changes must stay
# separate from the user's real records.
import os
import tempfile

import pytest

directory = tempfile.TemporaryDirectory()
os.environ["JOBFORGE_DATA"] = directory.name
os.environ.pop("JOBFORGE_DEMO", None)
os.environ.pop("JOBFORGE_PREVIEW", None)


@pytest.fixture(autouse=True)
def fresh_data():
    from sqlalchemy import delete

    from server.db import Record, Session, migrate

    migrate()
    with Session.begin() as db:
        db.execute(delete(Record))
        # Deleting the previous fixture's jobs creates catalog tombstones.
        # Isolate incremental synchronization tests from those older changes.
        db.connection().exec_driver_sql("DELETE FROM job_changes")
