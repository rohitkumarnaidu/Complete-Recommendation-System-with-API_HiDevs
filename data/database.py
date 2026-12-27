"""Database connection and session management."""

from __future__ import annotations

import os
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

from sqlalchemy import Engine, create_engine, event
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import StaticPool

from .models import Base

PROJECT_ROOT = Path(__file__).resolve().parent.parent
DEFAULT_DB_PATH = PROJECT_ROOT / "recommender.db"
DEFAULT_DATABASE_URL = f"sqlite:///{DEFAULT_DB_PATH}"


def resolve_database_url(database_url: str | None = None) -> str:
    """Resolve the database URL from argument, environment or default file."""
    url = database_url or os.getenv("DATABASE_URL") or DEFAULT_DATABASE_URL
    # Render/Heroku style ``postgres://`` URLs are not understood by SQLAlchemy 2.
    if url.startswith("postgres://"):
        url = url.replace("postgres://", "postgresql://", 1)
    return url


def create_db_engine(database_url: str | None = None, *, echo: bool = False) -> Engine:
    """Create a configured SQLAlchemy engine.

    SQLite is configured with ``check_same_thread=False`` so FastAPI worker
    threads can share the pool. In-memory SQLite uses ``StaticPool`` so every
    session sees the same database.
    """
    url = resolve_database_url(database_url)
    kwargs: dict = {"echo": echo, "future": True}
    if url.startswith("sqlite"):
        kwargs["connect_args"] = {"check_same_thread": False, "timeout": 30}
        if ":memory:" in url or url in {"sqlite://", "sqlite:///"}:
            kwargs["poolclass"] = StaticPool
        else:
            path = url.removeprefix("sqlite:///")
            if path and not path.startswith(":memory:"):
                Path(path).expanduser().resolve().parent.mkdir(parents=True, exist_ok=True)
    else:  # pragma: no cover - optional Postgres deployment path
        kwargs["pool_pre_ping"] = True

    engine = create_engine(url, **kwargs)

    if url.startswith("sqlite"):

        @event.listens_for(engine, "connect")
        def _set_sqlite_pragmas(dbapi_connection, _connection_record):  # type: ignore[no-untyped-def]
            cursor = dbapi_connection.cursor()
            cursor.execute("PRAGMA foreign_keys=ON")
            cursor.close()

    return engine


class DatabaseManager:
    """Owns an engine + session factory and exposes scoped sessions."""

    def __init__(self, database_url: str | None = None, *, echo: bool = False) -> None:
        self.url = resolve_database_url(database_url)
        self.engine = create_db_engine(self.url, echo=echo)
        self.session_factory = sessionmaker(
            bind=self.engine, autoflush=False, autocommit=False, expire_on_commit=False
        )

    def create_tables(self) -> None:
        Base.metadata.create_all(bind=self.engine)

    def drop_tables(self) -> None:
        Base.metadata.drop_all(bind=self.engine)

    @contextmanager
    def session_scope(self) -> Iterator[Session]:
        """Yield a session, commit on success, rollback and re-raise on error."""
        session = self.session_factory()
        try:
            yield session
            session.commit()
        except Exception:
            session.rollback()
            raise
        finally:
            session.close()

    @contextmanager
    def read_session(self) -> Iterator[Session]:
        """Yield a read-only session and always close it."""
        session = self.session_factory()
        try:
            yield session
        finally:
            session.close()

    def dispose(self) -> None:
        self.engine.dispose()
