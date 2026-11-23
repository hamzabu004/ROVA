"""SQLite tables (SQLModel). The schema is small on purpose; it moves to Postgres with the full plan."""

from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path

from sqlalchemy import event
from sqlmodel import Field, Session, SQLModel, create_engine


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


def iso(dt: datetime | None) -> str | None:
    if dt is None:
        return None
    if dt.tzinfo is None:  # SQLite drops tzinfo; values are always written in UTC
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.isoformat().replace("+00:00", "Z")


class Provider(SQLModel, table=True):
    id: int | None = Field(default=None, primary_key=True)
    name: str = Field(index=True, unique=True)
    kind: str  # nebius | nvidia | openai_compatible
    base_url: str
    api_key_enc: str | None = None
    timeout_s: float = 15.0
    headers_json: str = "{}"
    enabled: bool = True
    last_test_ok: bool | None = None
    last_test_at: datetime | None = None
    last_test_msg: str | None = None
    last_latency_ms: int | None = None
    created_at: datetime = Field(default_factory=utcnow)


class ModelSlot(SQLModel, table=True):
    slot: str = Field(primary_key=True)
    provider_id: int | None = Field(default=None, foreign_key="provider.id")
    model_id: str = ""
    temperature: float = 0.0
    max_tokens: int = 256
    timeout_s: float = 10.0
    updated_at: datetime = Field(default_factory=utcnow)


class Device(SQLModel, table=True):
    device_id: str = Field(primary_key=True)
    last_seen_at: datetime | None = None
    battery_v: float | None = None
    app_version: str | None = None


class CommandLog(SQLModel, table=True):
    id: int | None = Field(default=None, primary_key=True)
    type: str
    payload_json: str = "{}"
    result: str  # accepted | device_offline | rejected | not_ready
    target: str | None = None  # simulated | phone
    detail: str | None = None
    created_at: datetime = Field(default_factory=utcnow)


def make_engine(data_dir: Path):
    engine = create_engine(
        f"sqlite:///{data_dir / 'rova.db'}",
        connect_args={"check_same_thread": False},
    )

    @event.listens_for(engine, "connect")
    def _sqlite_pragmas(conn, _record):  # pragma: no cover - trivial
        cur = conn.cursor()
        cur.execute("PRAGMA foreign_keys=ON")
        cur.execute("PRAGMA journal_mode=WAL")
        cur.close()

    SQLModel.metadata.create_all(engine)
    return engine


def session(engine) -> Session:
    return Session(engine, expire_on_commit=False)
