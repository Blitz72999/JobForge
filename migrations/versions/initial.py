"""Append-only profile and file versions, mutable application aggregates."""

import sqlalchemy as sa
from alembic import op

revision = "001"
down_revision = None


def upgrade():
    op.create_table(
        "records",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("kind", sa.String, nullable=False, index=True),
        sa.Column("stamp", sa.String, nullable=False),
        sa.Column("body", sa.JSON, nullable=False),
        sa.Column("data", sa.LargeBinary),
    )


def downgrade():
    op.drop_table("records")
