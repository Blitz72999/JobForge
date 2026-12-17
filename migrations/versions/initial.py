# Revision 001 establishes the shared record store used by server/db.py. Future schema changes
# should be new revisions.
"""Append-only profile and file versions, mutable application aggregates."""

import sqlalchemy as sa
from alembic import op

revision = "001"
down_revision = None


# Index the record kind for frequent filtered reads. The optional binary column holds uploaded
# originals separately from JSON metadata.
def upgrade():
    op.create_table(
        "records",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("kind", sa.String, nullable=False, index=True),
        sa.Column("stamp", sa.String, nullable=False),
        sa.Column("body", sa.JSON, nullable=False),
        sa.Column("data", sa.LargeBinary),
    )


# Reversing the initial revision drops the entire table, including all stored application data.
def downgrade():
    op.drop_table("records")
