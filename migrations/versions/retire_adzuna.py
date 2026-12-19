# Move only untouched Adzuna excerpts out of the active catalog. Preserve the
# original record ID, timestamp and body for local recovery and backup export.
import json

from alembic import op

revision = "004"
down_revision = "003"

# Freeze the protection policy here so future cleanup changes cannot affect
# this migration when upgrading a much older installation.
PROTECTED = (
    "fullDescription",
    "manualEntry",
    "manualFields",
    "original",
    "saved",
    "drafts",
    "prepareRequested",
    "answers",
    "applied",
    "submitted",
    "followup",
    "notes",
    "history",
    "recoveredAt",
    "descriptionSource",
    "sample",
)


def upgrade():
    db = op.get_bind()
    # An older import may have no manualEntry marker. Its activity event
    # immediately follows it, and detached revisions/answers still count.
    linked = {
        int(value)
        for (value,) in db.exec_driver_sql("""
        SELECT json_extract(body,'$.job') FROM records WHERE kind IN ('revision','answer')
        UNION SELECT id-1 FROM records WHERE kind='activity' AND
        json_extract(body,'$.message')='Individual posting added'
    """)
        if str(value).isdecimal()
    }
    ids = []
    for ident, body in db.exec_driver_sql("""
        SELECT id,body FROM records WHERE kind='job' AND json_extract(body,'$.source')='Adzuna'
    """):
        j = json.loads(body)
        if ident in linked or j.get("status") != "Discovered" or any(j.get(k) for k in PROTECTED):
            continue
        # Multiple links to the same retired feed are still partial. Preserve
        # a record carrying a second provider's posting or unknown provenance.
        mixed = any(
            not isinstance(copy, dict) or copy.get("source") != "Adzuna"
            for copy in j.get("copies") or []
        )
        if mixed or j.get("sector") == "Federal":
            continue
        ids.append((ident,))
    if ids:
        db.exec_driver_sql(
            "UPDATE records SET kind='retired_adzuna' WHERE id=? AND kind='job'", ids
        )
        # Changing kind doesn't fire the catalog's DELETE trigger. Issue
        # tombstones so incremental clients and workers drop the job too.
        db.exec_driver_sql("INSERT OR REPLACE INTO job_changes(job) VALUES (?)", ids)


def downgrade():
    # The catalog UPDATE trigger rebuilds the original job index entry.
    op.execute("UPDATE records SET kind='job' WHERE kind='retired_adzuna'")
