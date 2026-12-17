# Alembic enters here from db.migrate. Use the same engine and table metadata as the running
# application so the correct database is upgraded.
from alembic import context

from server.db import Base, engine

with engine.begin() as connection:
    context.configure(connection=connection, target_metadata=Base.metadata)
    with context.begin_transaction():
        context.run_migrations()
