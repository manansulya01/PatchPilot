from __future__ import annotations

import os
from contextlib import contextmanager
from pathlib import Path
from typing import Iterator

from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker

from .models import Base

DEFAULT_SQLITE_PATH = Path(os.getenv("PATCHPILOT_DB_PATH", "data/patchpilot.db"))
_INITIALIZED: set[str] = set()


def get_database_url(db_path: str | Path | None = None) -> str:
    url = os.getenv("PATCHPILOT_DATABASE_URL") or os.getenv("DATABASE_URL")
    if url:
        # Render/Heroku style postgres:// -> postgresql+psycopg://
        if url.startswith("postgres://"):
            url = "postgresql+psycopg://" + url[len("postgres://"):]
        elif url.startswith("postgresql://") and "+" not in url.split("://", 1)[0]:
            url = "postgresql+psycopg://" + url[len("postgresql://"):]
        return url
    path = Path(db_path) if db_path else DEFAULT_SQLITE_PATH
    path.parent.mkdir(parents=True, exist_ok=True)
    return f"sqlite:///{path.as_posix()}"


def get_engine(db_path: str | Path | None = None, database_url: str | None = None):
    url = database_url or get_database_url(db_path)
    connect_args = {}
    if url.startswith("sqlite"):
        connect_args["check_same_thread"] = False
    engine = create_engine(url, future=True, pool_pre_ping=True, connect_args=connect_args)
    return engine


_ENGINE = None
_SESSION_FACTORY = None


def _engine_key() -> str:
    return get_database_url()


def get_session_factory(db_path: str | Path | None = None, database_url: str | None = None):
    global _ENGINE, _SESSION_FACTORY
    key = database_url or get_database_url(db_path)
    if _ENGINE is None or _engine_key() != key:
        _ENGINE = get_engine(db_path, database_url)
        _SESSION_FACTORY = sessionmaker(bind=_ENGINE, autoflush=False, autocommit=False, expire_on_commit=False, future=True)
        _INITIALIZED.discard(key)
    return _SESSION_FACTORY


@contextmanager
def db_session(db_path: str | Path | None = None, database_url: str | None = None) -> Iterator[Session]:
    ensure_db(db_path, database_url)
    factory = get_session_factory(db_path, database_url)
    session = factory()
    try:
        yield session
        session.commit()
    except Exception:
        session.rollback()
        raise
    finally:
        session.close()


def _alembic_config(database_url: str):
    from alembic.config import Config
    root = Path(__file__).resolve().parents[1]
    cfg = Config(str(root / "alembic.ini"))
    cfg.set_main_option("script_location", str(root / "alembic"))
    cfg.set_main_option("sqlalchemy.url", database_url)
    return cfg


def init_db(db_path: str | Path | None = None, database_url: str | None = None) -> None:
    key = database_url or get_database_url(db_path)
    if key in _INITIALIZED:
        return
    engine = get_engine(db_path, database_url)
    # Use Alembic migrations when available; preserve compatibility with existing create_all DBs.
    try:
        from alembic import command
        from alembic.runtime.migration import MigrationContext
        from alembic.script import ScriptDirectory

        cfg = _alembic_config(key)
        script = ScriptDirectory.from_config(cfg)
        head = script.get_current_head()
        with engine.connect() as conn:
            ctx = MigrationContext.configure(conn)
            current = ctx.get_current_revision()
            from sqlalchemy import inspect as sa_inspect
            table_names = set(sa_inspect(conn).get_table_names())
        has_app_tables = bool(table_names.intersection({"users", "repositories", "scans", "findings"}))
        has_alembic = "alembic_version" in table_names
        if has_app_tables and not has_alembic:
            command.stamp(cfg, head)
        command.upgrade(cfg, "head")
    except Exception:
        # Fallback for environments without alembic config or unexpected migration issues.
        Base.metadata.create_all(bind=engine)
    get_session_factory(db_path, database_url)
    _INITIALIZED.add(key)


def ensure_db(db_path: str | Path | None = None, database_url: str | None = None) -> None:
    key = database_url or get_database_url(db_path)
    if key not in _INITIALIZED:
        init_db(db_path, database_url)


def reset_db_state_for_tests() -> None:
    global _ENGINE, _SESSION_FACTORY
    if _ENGINE is not None:
        _ENGINE.dispose()
    _ENGINE = None
    _SESSION_FACTORY = None
    _INITIALIZED.clear()