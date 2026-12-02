from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path


def _env_bool(name: str, default: bool) -> bool:
    val = os.getenv(name)
    if val is None:
        return default
    return val.strip().lower() in {"1", "true", "yes", "on"}


def _env_int(name: str, default: int, *, minimum: int | None = None, maximum: int | None = None) -> int:
    raw = os.getenv(name)
    if raw is None or raw.strip() == "":
        value = default
    else:
        try:
            value = int(raw)
        except ValueError as exc:
            raise ValueError(f"{name} must be an integer") from exc
    if minimum is not None and value < minimum:
        raise ValueError(f"{name} must be >= {minimum}")
    if maximum is not None and value > maximum:
        raise ValueError(f"{name} must be <= {maximum}")
    return value


@dataclass(frozen=True)
class Settings:
    app_env: str
    database_url: str | None
    sqlite_path: Path
    auth_session_ttl_hours: int
    login_rate_limit_window_seconds: int
    login_rate_limit_max_attempts: int
    audit_retention_days: int
    scan_job_poll_seconds: float
    scan_job_stale_minutes: int
    bootstrap_admin_email: str | None
    bootstrap_admin_password: str | None
    allow_registration: bool
    secure_cookies: bool
    cors_origins: list[str]


_SETTINGS: Settings | None = None


def load_settings() -> Settings:
    app_env = os.getenv("PATCHPILOT_ENV", "development").strip().lower()
    database_url = os.getenv("PATCHPILOT_DATABASE_URL") or os.getenv("DATABASE_URL")
    sqlite_path = Path(os.getenv("PATCHPILOT_DB_PATH", "data/patchpilot.db"))
    cors_raw = os.getenv("PATCHPILOT_CORS_ORIGINS", "")
    cors_origins = [o.strip() for o in cors_raw.split(",") if o.strip()]
    return Settings(
        app_env=app_env,
        database_url=database_url,
        sqlite_path=sqlite_path,
        auth_session_ttl_hours=_env_int("PATCHPILOT_SESSION_TTL_HOURS", 24 * 7, minimum=1, maximum=24 * 30),
        login_rate_limit_window_seconds=_env_int("PATCHPILOT_LOGIN_RATE_WINDOW_SECONDS", 300, minimum=10, maximum=3600),
        login_rate_limit_max_attempts=_env_int("PATCHPILOT_LOGIN_RATE_MAX_ATTEMPTS", 10, minimum=1, maximum=100),
        audit_retention_days=_env_int("PATCHPILOT_AUDIT_RETENTION_DAYS", 90, minimum=1, maximum=3650),
        scan_job_poll_seconds=float(os.getenv("PATCHPILOT_SCAN_POLL_SECONDS", "2")),
        scan_job_stale_minutes=_env_int("PATCHPILOT_SCAN_STALE_MINUTES", 30, minimum=1, maximum=24 * 60),
        bootstrap_admin_email=os.getenv("PATCHPILOT_BOOTSTRAP_ADMIN_EMAIL"),
        bootstrap_admin_password=os.getenv("PATCHPILOT_BOOTSTRAP_ADMIN_PASSWORD"),
        allow_registration=_env_bool("PATCHPILOT_ALLOW_REGISTRATION", True),
        secure_cookies=_env_bool("PATCHPILOT_SECURE_COOKIES", app_env == "production"),
        cors_origins=cors_origins,
    )


def get_settings() -> Settings:
    global _SETTINGS
    if _SETTINGS is None:
        _SETTINGS = load_settings()
    return _SETTINGS


def reset_settings_cache() -> None:
    global _SETTINGS
    _SETTINGS = None