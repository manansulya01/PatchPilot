from __future__ import annotations

import os
import sqlite3
from contextlib import contextmanager
from pathlib import Path
from typing import Iterator

DEFAULT_DB_PATH = Path(os.getenv("PATCHPILOT_DB_PATH", "data/patchpilot.db"))

SCHEMA_VERSION = 1
_INITIALIZED: set[str] = set()
_INITIALIZING: set[str] = set()


def _ensure_parent(path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)


def connect(db_path: str | Path | None = None) -> sqlite3.Connection:
    path = Path(db_path) if db_path else DEFAULT_DB_PATH
    _ensure_parent(path)
    conn = sqlite3.connect(str(path), timeout=30, isolation_level=None)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute("PRAGMA foreign_keys=ON")
    conn.execute("PRAGMA busy_timeout=30000")
    return conn


@contextmanager
def db_session(db_path: str | Path | None = None, *, _skip_ensure: bool = False) -> Iterator[sqlite3.Connection]:
    if not _skip_ensure:
        ensure_db(db_path)
    conn = connect(db_path)
    try:
        yield conn
    finally:
        conn.close()


def init_db(db_path: str | Path | None = None) -> None:
    path = str(Path(db_path) if db_path else DEFAULT_DB_PATH)
    if path in _INITIALIZED or path in _INITIALIZING:
        return
    _INITIALIZING.add(path)
    try:
        with db_session(db_path, _skip_ensure=True) as conn:
            conn.execute(
                "CREATE TABLE IF NOT EXISTS schema_migrations (version INTEGER PRIMARY KEY, applied_at TEXT NOT NULL)"
            )
            row = conn.execute("SELECT MAX(version) AS v FROM schema_migrations").fetchone()
            current = int(row["v"] or 0)
            if current < 1:
                _apply_v1(conn)
                conn.execute(
                    "INSERT OR IGNORE INTO schema_migrations(version, applied_at) VALUES (1, datetime('now'))"
                )
        _INITIALIZED.add(path)
    finally:
        _INITIALIZING.discard(path)


def ensure_db(db_path: str | Path | None = None) -> None:
    path = str(Path(db_path) if db_path else DEFAULT_DB_PATH)
    if path not in _INITIALIZED:
        init_db(db_path)


def _apply_v1(conn: sqlite3.Connection) -> None:
    conn.executescript(
        """
        CREATE TABLE IF NOT EXISTS repositories (
            id TEXT PRIMARY KEY,
            name TEXT NOT NULL,
            path TEXT NOT NULL,
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL,
            last_scanned_at TEXT,
            last_scan_id TEXT,
            metadata_json TEXT NOT NULL DEFAULT '{}'
        );

        CREATE TABLE IF NOT EXISTS scans (
            id TEXT PRIMARY KEY,
            repository_id TEXT NOT NULL,
            status TEXT NOT NULL,
            started_at TEXT NOT NULL,
            completed_at TEXT,
            files_inspected INTEGER NOT NULL DEFAULT 0,
            truncated INTEGER NOT NULL DEFAULT 0,
            inventory_json TEXT NOT NULL DEFAULT '{}',
            findings_summary_json TEXT NOT NULL DEFAULT '{}',
            error TEXT,
            FOREIGN KEY(repository_id) REFERENCES repositories(id) ON DELETE CASCADE
        );
        CREATE INDEX IF NOT EXISTS idx_scans_repo_started ON scans(repository_id, started_at DESC);

        CREATE TABLE IF NOT EXISTS findings (
            id TEXT PRIMARY KEY,
            repository_id TEXT NOT NULL,
            finding_key TEXT NOT NULL,
            category TEXT NOT NULL,
            title TEXT NOT NULL,
            description TEXT NOT NULL,
            affected_component TEXT NOT NULL,
            ecosystem TEXT,
            installed_version TEXT,
            target_version TEXT,
            severity TEXT NOT NULL,
            confidence TEXT NOT NULL,
            evidence_json TEXT NOT NULL DEFAULT '[]',
            source_files_json TEXT NOT NULL DEFAULT '[]',
            explanation TEXT NOT NULL DEFAULT '',
            recommended_action TEXT NOT NULL DEFAULT '',
            verification_status TEXT NOT NULL DEFAULT 'NOT_RUN',
            first_detected_at TEXT NOT NULL,
            last_detected_at TEXT NOT NULL,
            status TEXT NOT NULL DEFAULT 'OPEN',
            advisory_ids_json TEXT NOT NULL DEFAULT '[]',
            tags_json TEXT NOT NULL DEFAULT '[]',
            latest_scan_id TEXT,
            raw_json TEXT NOT NULL DEFAULT '{}',
            UNIQUE(repository_id, finding_key),
            FOREIGN KEY(repository_id) REFERENCES repositories(id) ON DELETE CASCADE
        );
        CREATE INDEX IF NOT EXISTS idx_findings_repo_status ON findings(repository_id, status);
        CREATE INDEX IF NOT EXISTS idx_findings_repo_severity ON findings(repository_id, severity);
        CREATE INDEX IF NOT EXISTS idx_findings_repo_category ON findings(repository_id, category);
        """
    )