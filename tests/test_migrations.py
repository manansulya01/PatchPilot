import os
import sqlite3
from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config


def _alembic_cfg(db_url: str) -> Config:
    root = Path(__file__).resolve().parents[1]
    cfg = Config(str(root / "alembic.ini"))
    cfg.set_main_option("script_location", str(root / "alembic"))
    cfg.set_main_option("sqlalchemy.url", db_url)
    return cfg


def test_alembic_upgrade_and_downgrade(tmp_path):
    db = tmp_path / "mig.db"
    url = f"sqlite:///{db.as_posix()}"
    cfg = _alembic_cfg(url)
    command.upgrade(cfg, "head")
    # verify tables exist
    con = sqlite3.connect(db)
    tables = {r[0] for r in con.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()}
    assert {"users", "auth_sessions", "repositories", "scans", "findings", "audit_events", "alembic_version"}.issubset(tables)
    con.close()
    command.downgrade(cfg, "base")
    con = sqlite3.connect(db)
    tables = {r[0] for r in con.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()}
    assert "users" not in tables
    con.close()


def test_existing_create_all_db_upgrades(tmp_path, monkeypatch):
    # Simulate an existing DB created before Alembic
    db = tmp_path / "legacy.db"
    monkeypatch.setenv("PATCHPILOT_DB_PATH", str(db))
    monkeypatch.delenv("PATCHPILOT_DATABASE_URL", raising=False)
    monkeypatch.delenv("DATABASE_URL", raising=False)
    import core.config as cfgmod
    import core.db as dbmod
    cfgmod.reset_settings_cache()
    dbmod.reset_db_state_for_tests()

    # create legacy schema via create_all
    engine = dbmod.get_engine(db)
    from core.models import Base
    Base.metadata.create_all(bind=engine)
    # insert a user row to ensure data is preserved
    with engine.begin() as conn:
        conn.exec_driver_sql("INSERT INTO users (id,email,password_hash,role,is_active,created_at,updated_at) VALUES ('u1','a@b.com','x','user',1,'2026-01-01T00:00:00+00:00','2026-01-01T00:00:00+00:00')")
    dbmod.reset_db_state_for_tests()

    # Now init_db should stamp and upgrade without losing data
    dbmod.init_db(db)
    con = sqlite3.connect(db)
    tables = {r[0] for r in con.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()}
    assert "alembic_version" in tables
    rows = con.execute("SELECT email FROM users").fetchall()
    assert ("a@b.com",) in rows
    # 0002 columns should exist
    cols = {r[1] for r in con.execute("PRAGMA table_info(scans)").fetchall()}
    assert "params_json" in cols
    assert "attempt_count" in cols
    con.close()
    dbmod.reset_db_state_for_tests()
    cfgmod.reset_settings_cache()


def test_fresh_db_init(tmp_path, monkeypatch):
    db = tmp_path / "fresh.db"
    monkeypatch.setenv("PATCHPILOT_DB_PATH", str(db))
    monkeypatch.delenv("PATCHPILOT_DATABASE_URL", raising=False)
    monkeypatch.delenv("DATABASE_URL", raising=False)
    import core.config as cfgmod
    import core.db as dbmod
    cfgmod.reset_settings_cache()
    dbmod.reset_db_state_for_tests()
    dbmod.init_db(db)
    con = sqlite3.connect(db)
    tables = {r[0] for r in con.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()}
    assert "alembic_version" in tables
    assert "users" in tables
    con.close()
    dbmod.reset_db_state_for_tests()
    cfgmod.reset_settings_cache()


def test_postgres_init_and_migrations(monkeypatch):
    url = os.getenv("PATCHPILOT_TEST_DATABASE_URL")
    if not url:
        pytest.skip("PATCHPILOT_TEST_DATABASE_URL not set")
    # normalize
    if url.startswith("postgres://"):
        url = "postgresql+psycopg://" + url[len("postgres://"):]
    elif url.startswith("postgresql://") and "+" not in url.split("://", 1)[0]:
        url = "postgresql+psycopg://" + url[len("postgresql://"):]
    import core.config as cfgmod
    import core.db as dbmod
    from core.store import create_user, create_repository, create_scan, complete_scan, list_repositories
    from core.models import Base
    from sqlalchemy import create_engine, text

    monkeypatch.setenv("PATCHPILOT_DATABASE_URL", url)
    monkeypatch.delenv("DATABASE_URL", raising=False)
    cfgmod.reset_settings_cache()
    dbmod.reset_db_state_for_tests()
    # clean schema
    eng = create_engine(url, future=True)
    with eng.begin() as conn:
        conn.execute(text("DROP SCHEMA public CASCADE; CREATE SCHEMA public;"))
    eng.dispose()

    dbmod.init_db(database_url=url)
    # verify basic operations
    user = create_user("pg@example.com", "password123", role="admin")
    repo = create_repository("pg-repo", str(Path.cwd()), owner_id=user["id"])
    scan = create_scan(repo["id"], requested_by_user_id=user["id"])
    complete_scan(scan["id"], inventory={"files_inspected": 1, "truncated": False}, findings_report={"summary": {"total": 0}, "findings": []})
    repos = list_repositories(owner_id=user["id"])
    assert len(repos) == 1
    dbmod.reset_db_state_for_tests()
    cfgmod.reset_settings_cache()
