# Owns the SQLite connection and shared record table. Handlers choose the transaction boundary
# and pass the session into these helpers.
from datetime import UTC, datetime

from alembic import command, config
from fastapi import HTTPException
from sqlalchemy import JSON, create_engine, event, select
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, sessionmaker

from .paths import HOME, ROOT

engine = create_engine(
    "sqlite:///" + str(HOME / "jobforge.db"),
    connect_args={"timeout": 15, "check_same_thread": False},
)


@event.listens_for(engine, "connect")
def secure_delete(connection, _):
    connection.execute("PRAGMA secure_delete=ON")


Session = sessionmaker(engine, expire_on_commit=False)


def now():
    return datetime.now(UTC).isoformat()


class Base(DeclarativeBase):
    pass


# kind distinguishes jobs, profiles, activity and other records. Keep large original files
# deferred until a download actually requests their bytes.
class Record(Base):
    __tablename__ = "records"
    id: Mapped[int] = mapped_column(primary_key=True)
    kind: Mapped[str] = mapped_column(index=True)
    stamp: Mapped[str] = mapped_column(default=now)
    body: Mapped[dict] = mapped_column(JSON)
    data: Mapped[bytes | None] = mapped_column(deferred=True)

    def public(self):
        return dict(self.body, id=self.id, stamp=self.stamp)


# Use the project's Alembic configuration so startup can apply pending schema changes before
# any routes query records.
def migrate():
    command.upgrade(config.Config(str(ROOT / "alembic.ini")), "head")


# Flush the row to obtain an ID the caller can reference within the same transaction.
def add(db, kind, body, **kw):
    row = Record(kind=kind, body=body, **kw)
    db.add(row)
    db.flush()
    return row


def audit(db, message):
    add(db, "activity", {"message": message})


def rows(db, kind, n=None):
    return db.scalars(select(Record).where(Record.kind == kind).order_by(Record.id.desc()).limit(n))


# Read the latest stored value for one record kind. Callers merge missing values with their own
# defaults.
def latest(db, kind):
    row = rows(db, kind, 1).first()
    return row.body if row else {}


def get(db, kind, id):
    row = db.get(Record, id)
    if not row or row.kind != kind:
        raise HTTPException(404, "Record unavailable")
    return row
