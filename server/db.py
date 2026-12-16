import os
from datetime import UTC, datetime
from pathlib import Path

from alembic import command, config
from fastapi import HTTPException
from sqlalchemy import JSON, create_engine, event, select
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, sessionmaker

ROOT = Path(__file__).resolve().parents[1]
HOME = Path(os.getenv("JOBFORGE_DATA", ROOT / "data")).resolve()
HOME.mkdir(parents=True, exist_ok=True, mode=0o700)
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


class Record(Base):
    __tablename__ = "records"
    id: Mapped[int] = mapped_column(primary_key=True)
    kind: Mapped[str] = mapped_column(index=True)
    stamp: Mapped[str] = mapped_column(default=now)
    body: Mapped[dict] = mapped_column(JSON)
    data: Mapped[bytes | None] = mapped_column(deferred=True)

    def public(self):
        return dict(self.body, id=self.id, stamp=self.stamp)


def migrate():
    command.upgrade(config.Config(str(ROOT / "alembic.ini")), "head")


def add(db, kind, body, **kw):
    row = Record(kind=kind, body=body, **kw)
    db.add(row)
    db.flush()
    return row


def audit(db, message):
    add(db, "activity", {"message": message})


def rows(db, kind, n=None):
    return db.scalars(select(Record).where(Record.kind == kind).order_by(Record.id.desc()).limit(n))


def latest(db, kind):
    row = rows(db, kind, 1).first()
    return row.body if row else {}


def get(db, kind, id):
    row = db.get(Record, id)
    if not row or row.kind != kind:
        raise HTTPException(404, "Record unavailable")
    return row
