# Repair the sector from the publisher or an official application URL on
# old JSearch imports. Do not rewrite drafts, provider IDs or user corrections.
import json
import re

from alembic import op

revision = "003"
down_revision = "002"


def upgrade():
    db = op.get_bind()
    records = db.exec_driver_sql("""SELECT id, body FROM records
        WHERE kind='job' AND json_extract(body,'$.source') LIKE 'JSearch%'""")
    for identity, raw in records:
        job = json.loads(raw)
        if (
            job.get("manualEntry")
            or job.get("sector") == "Federal"
            or "sector" in (job.get("manualFields") or [])
            or (
                "sector" in (job.get("original") or {})
                and job["original"]["sector"] != job.get("sector")
            )
        ):
            continue
        publisher = re.fullmatch(r"JSearch\s*·\s*USA\s*Jobs(?:\.gov)?", job["source"], re.I)
        official = re.match(
            r"^https?://(?:[\w-]+\.)*usajobs\.gov(?:[/?#]|$)", job.get("url") or "", re.I
        )
        if publisher or official:
            db.exec_driver_sql(
                """UPDATE records SET body=json_set(body,'$.sector','Federal')
                WHERE id=?""",
                (identity,),
            )


def downgrade():
    # Source corrections cannot be distinguished from later manual decisions.
    pass
