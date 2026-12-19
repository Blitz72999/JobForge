# The desktop requests changes after a cursor. Keep only the newest revision
# per job, including an ID-only tombstone after deletion. Existing job bodies
# stay untouched. SQLite allocates a fresh cursor even when IDs are reused.
from alembic import op

revision = "002"
down_revision = "001"


def upgrade():
    op.execute("""CREATE TABLE job_changes (
        seq INTEGER PRIMARY KEY AUTOINCREMENT,
        job INTEGER NOT NULL UNIQUE,
        company TEXT,
        provider TEXT,
        status TEXT,
        requested INTEGER
    )""")
    # Materialize fields used by the board and document workers so they can
    # narrow candidates before decoding any large documents.
    cols = """id, json_extract(body,'$.company'),json_extract(body,'$.source'), json_extract(body,'$.status'),
        coalesce(json_extract(body,'$.prepareRequested'),0)"""
    op.execute(
        f"INSERT INTO job_changes(job,company,provider,status,requested) SELECT {cols} FROM records WHERE kind='job'"
    )
    for event in ("INSERT", "UPDATE"):
        values = cols.replace("id,", "NEW.id,", 1).replace("body,", "NEW.body,")
        op.execute(f"""CREATE TRIGGER jobs_{event} AFTER {event} ON records
          WHEN NEW.kind='job' BEGIN
            INSERT OR REPLACE INTO job_changes(job,company,provider,status,requested) VALUES ({values});
          END""")
    op.execute("""CREATE TRIGGER jobs_delete AFTER DELETE ON records
        WHEN OLD.kind='job' BEGIN
        INSERT OR REPLACE INTO job_changes(job) VALUES (OLD.id);
        END""")
    for field in ("status", "provider", "requested"):
        op.create_index("by_" + field, "job_changes", [field, "job"])


def downgrade():
    for event in ("insert", "update", "delete"):
        op.execute("DROP TRIGGER jobs_" + event)
    op.drop_table("job_changes")
