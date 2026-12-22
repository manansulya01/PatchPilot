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


def _env_float(name: str, default: float, *, minimum: float | None = None, maximum: float | None = None) -> float:
    raw = os.getenv(name)
    if raw is None or raw.strip() == "":
        value = default
    else:
        try:
            value = float(raw)
        except ValueError as exc:
            raise ValueError(f"{name} must be a number") from exc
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
    webhook_job_poll_seconds: float
    bootstrap_admin_email: str | None
    bootstrap_admin_password: str | None
    allow_registration: bool
    secure_cookies: bool
    cors_origins: list[str]
    github_app_id: str | None
    github_app_private_key: str | None
    github_client_id: str | None
    github_client_secret: str | None
    github_webhook_secret: str | None
    github_redirect_uri: str | None
    github_api_base: str
    github_api_timeout_seconds: float = 20.0
    max_request_body_bytes: int = 1_048_576
    rate_limit_backend: str = "auto"
    ai_request_rate_limit_per_minute: int = 30
    webhook_rate_limit_per_minute: int = 600
    max_active_scans_per_repository: int = 3
    max_active_verifications_per_patch: int = 5
    register_rate_limit_window_seconds: int = 300
    register_rate_limit_max_attempts: int = 10
    verification_timeout_seconds: int = 120
    verification_image: str = "python:3.12-slim"
    verification_container_user: str = ""
    verification_worker_poll_seconds: float = 2.0
    verification_lease_seconds: int = 300
    verification_queued_default: bool = True
    token_encryption_key: str | None = None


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
        webhook_job_poll_seconds=float(os.getenv("PATCHPILOT_WEBHOOK_POLL_SECONDS", "2")),
        bootstrap_admin_email=os.getenv("PATCHPILOT_BOOTSTRAP_ADMIN_EMAIL"),
        bootstrap_admin_password=os.getenv("PATCHPILOT_BOOTSTRAP_ADMIN_PASSWORD"),
        allow_registration=_env_bool("PATCHPILOT_ALLOW_REGISTRATION", True),
        secure_cookies=_env_bool("PATCHPILOT_SECURE_COOKIES", app_env == "production"),
        cors_origins=cors_origins,
        github_app_id=os.getenv("PATCHPILOT_GITHUB_APP_ID"),
        github_app_private_key=os.getenv("PATCHPILOT_GITHUB_APP_PRIVATE_KEY"),
        github_client_id=os.getenv("PATCHPILOT_GITHUB_CLIENT_ID"),
        github_client_secret=os.getenv("PATCHPILOT_GITHUB_CLIENT_SECRET"),
        github_webhook_secret=os.getenv("PATCHPILOT_GITHUB_WEBHOOK_SECRET"),
        github_redirect_uri=os.getenv("PATCHPILOT_GITHUB_REDIRECT_URI"),
        github_api_base=os.getenv("PATCHPILOT_GITHUB_API_BASE", "https://api.github.com").rstrip("/"),
        github_api_timeout_seconds=_env_float("PATCHPILOT_GITHUB_API_TIMEOUT_SECONDS", 20.0, minimum=1.0, maximum=120.0),
        max_request_body_bytes=_env_int("PATCHPILOT_MAX_REQUEST_BODY_BYTES", 1_048_576, minimum=1024, maximum=50_000_000),
        rate_limit_backend=os.getenv("PATCHPILOT_RATE_LIMIT_BACKEND", "auto").strip().lower(),
        ai_request_rate_limit_per_minute=_env_int("PATCHPILOT_AI_RATE_LIMIT_PER_MINUTE", 30, minimum=1, maximum=1000),
        webhook_rate_limit_per_minute=_env_int("PATCHPILOT_WEBHOOK_RATE_LIMIT_PER_MINUTE", 600, minimum=1, maximum=100000),
        max_active_scans_per_repository=_env_int("PATCHPILOT_MAX_ACTIVE_SCANS_PER_REPOSITORY", 3, minimum=1, maximum=100),
        max_active_verifications_per_patch=_env_int("PATCHPILOT_MAX_ACTIVE_VERIFICATIONS_PER_PATCH", 5, minimum=1, maximum=100),
        register_rate_limit_window_seconds=_env_int("PATCHPILOT_REGISTER_RATE_WINDOW_SECONDS", 300, minimum=10, maximum=3600),
        register_rate_limit_max_attempts=_env_int("PATCHPILOT_REGISTER_RATE_MAX_ATTEMPTS", 10, minimum=1, maximum=100),
        verification_timeout_seconds=_env_int("PATCHPILOT_VERIFICATION_TIMEOUT_SECONDS", 120, minimum=1, maximum=600),
        verification_image=os.getenv("PATCHPILOT_VERIFICATION_IMAGE", "python:3.12-slim").strip() or "python:3.12-slim",
        verification_container_user=os.getenv("PATCHPILOT_VERIFICATION_CONTAINER_USER", "").strip(),
        verification_worker_poll_seconds=_env_float("PATCHPILOT_VERIFICATION_WORKER_POLL_SECONDS", 2.0, minimum=0.1, maximum=60.0),
        verification_lease_seconds=_env_int("PATCHPILOT_VERIFICATION_LEASE_SECONDS", 300, minimum=30, maximum=3600),
        verification_queued_default=_env_bool("PATCHPILOT_VERIFICATION_QUEUED_DEFAULT", True),
        token_encryption_key=os.getenv("PATCHPILOT_TOKEN_ENCRYPTION_KEY"),
    )


def get_settings() -> Settings:
    global _SETTINGS
    if _SETTINGS is None:
        _SETTINGS = load_settings()
    return _SETTINGS


def reset_settings_cache() -> None:
    global _SETTINGS
    _SETTINGS = None