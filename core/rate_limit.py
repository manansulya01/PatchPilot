"""Shared rate limiting.

Two backends:
- ``database`` (default): atomic fixed-window counters in the application
  database (works for SQLite and PostgreSQL), so every process/worker in a
  deployment shares enforcement.
- ``memory``: the original per-process limiter (local development/tests).

If the database backend raises during enforcement, the limiter falls back
to the in-memory backend for that call (never silently disabled) and logs
the failure. ``PATCHPILOT_RATE_LIMIT_BACKEND=auto|database|memory``.
"""
from __future__ import annotations

import logging
import math
import threading
import time
from datetime import datetime, timezone
from typing import Any

from sqlalchemy import delete, select

from .config import get_settings
from .db import db_session
from .models import RateLimitCounter

log = logging.getLogger(__name__)

_MEMORY_LOCK = threading.Lock()
_MEMORY_ATTEMPTS: dict[str, list[float]] = {}


class RateLimitExceeded(PermissionError):
    def __init__(self, message: str, retry_after_seconds: int = 60, limit: int = 0, remaining: int = 0):
        super().__init__(message)
        self.retry_after_seconds = retry_after_seconds
        self.limit = limit
        self.remaining = remaining


def _backend() -> str:
    choice = (get_settings().rate_limit_backend or "auto").strip().lower()
    if choice in {"memory", "database"}:
        return choice
    return "database"


def check_memory_limit(key: str, window_seconds: int, max_attempts: int, message: str = "Too many attempts. Try again later.") -> dict[str, Any]:
    now = time.monotonic()
    window = max(1, int(window_seconds))
    limit = max(1, int(max_attempts))
    with _MEMORY_LOCK:
        attempts = [t for t in _MEMORY_ATTEMPTS.get(key, []) if t > now - window]
        if len(attempts) >= limit:
            retry_after = max(1, int(window - (now - attempts[0])))
            _MEMORY_ATTEMPTS[key] = attempts
            raise RateLimitExceeded(message, retry_after_seconds=retry_after, limit=limit, remaining=0)
        attempts.append(now)
        _MEMORY_ATTEMPTS[key] = attempts
        return {"allowed": True, "remaining": limit - len(attempts), "limit": limit, "retry_after_seconds": 0}


def _increment_counter(key: str, window_start: int, db_path=None) -> int:
    """Atomic increment of one fixed-window counter; returns the new count."""
    with db_session(db_path) as session:
        dialect = session.bind.dialect.name if session.bind is not None else "sqlite"
        now = datetime.now(timezone.utc)
        if dialect == "postgresql":
            from sqlalchemy.dialects.postgresql import insert as _insert
        else:
            from sqlalchemy.dialects.sqlite import insert as _insert
        stmt = _insert(RateLimitCounter).values(key=key, window_start=window_start, count=1, updated_at=now)
        stmt = stmt.on_conflict_do_update(
            index_elements=[RateLimitCounter.key, RateLimitCounter.window_start],
            set_={"count": RateLimitCounter.count + 1, "updated_at": now},
        )
        session.execute(stmt)
        session.flush()
        count = session.scalar(
            select(RateLimitCounter.count).where(
                RateLimitCounter.key == key, RateLimitCounter.window_start == window_start
            )
        )
        return int(count or 0)


def check_limit(key: str, window_seconds: int, max_attempts: int, message: str = "Too many attempts. Try again later.", db_path=None) -> dict[str, Any]:
    """Enforce a shared fixed-window limit; raises RateLimitExceeded."""
    window = max(1, int(window_seconds))
    limit = max(1, int(max_attempts))
    backend = _backend()
    if backend == "memory":
        return check_memory_limit(key, window, limit, message)
    window_start = int(time.time() // window) * window
    try:
        count = _increment_counter(key, window_start, db_path=db_path)
    except Exception:
        log.exception("shared rate limit backend failed; falling back to in-memory enforcement")
        return check_memory_limit(key, window, limit, message)
    remaining = max(0, limit - count)
    if count > limit:
        retry_after = max(1, int(window_start + window - time.time()))
        raise RateLimitExceeded(message, retry_after_seconds=retry_after, limit=limit, remaining=0)
    return {"allowed": True, "remaining": remaining, "limit": limit, "retry_after_seconds": 0}


def prune_counters(older_than_seconds: int = 3600, db_path=None) -> int:
    cutoff = int(time.time()) - max(60, int(older_than_seconds))
    with db_session(db_path) as session:
        result = session.execute(delete(RateLimitCounter).where(RateLimitCounter.window_start < cutoff))
        return int(result.rowcount or 0)


def reset_limits_for_tests(db_path=None) -> None:
    with _MEMORY_LOCK:
        _MEMORY_ATTEMPTS.clear()
    try:
        with db_session(db_path) as session:
            session.execute(delete(RateLimitCounter))
    except Exception:
        pass
