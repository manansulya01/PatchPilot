from __future__ import annotations

from pathlib import Path
from typing import Any

from sqlalchemy import func, select, text

from .db import db_session, get_engine
from .models import Finding, Notification, PullRequest, Repository, Scan, VerificationRun


def readiness(db_path: str | Path | None = None) -> dict[str, Any]:
    from .config import get_settings

    settings = get_settings()
    checks: dict[str, Any] = {}
    try:
        with db_session(db_path) as session:
            session.execute(text("SELECT 1"))
        checks["database"] = {"status": "ok"}
    except Exception as exc:
        checks["database"] = {"status": "error", "detail": type(exc).__name__}
    try:
        from alembic.script import ScriptDirectory

        from .db import _alembic_config

        cfg = _alembic_config("sqlite://")
        head = ScriptDirectory.from_config(cfg).get_current_head()
        engine = get_engine(db_path)
        from alembic.runtime.migration import MigrationContext

        with engine.connect() as conn:
            current = MigrationContext.configure(conn).get_current_revision()
        checks["migrations"] = {
            "status": "ok" if current == head else "behind",
            "current": current,
            "head": head,
        }
    except Exception as exc:
        checks["migrations"] = {"status": "error", "detail": type(exc).__name__}
    if settings.app_env == "production":
        checks["encryption_key"] = {"status": "ok" if settings.token_encryption_key else "missing"}
    ready = (
        checks["database"]["status"] == "ok"
        and checks["migrations"]["status"] == "ok"
        and checks.get("encryption_key", {"status": "ok"})["status"] == "ok"
    )
    return {"status": "ready" if ready else "not_ready", "checks": checks}


def render_user_metrics(user_id: str, db_path: str | Path | None = None) -> str:
    """Render owner-scoped Prometheus text metrics for one user."""
    with db_session(db_path) as session:
        owned_repos = select(Repository.id).where(Repository.owner_id == user_id)

        def count(model, *extra):
            stmt = select(func.count()).select_from(model).where(model.repository_id.in_(owned_repos))
            for cond in extra:
                stmt = stmt.where(cond)
            return int(session.scalar(stmt) or 0)

        repositories = int(session.scalar(select(func.count()).select_from(Repository).where(Repository.owner_id == user_id)) or 0)
        open_findings = count(Finding, Finding.status == "OPEN")
        queued_scans = count(Scan, Scan.status == "QUEUED")
        running_scans = count(Scan, Scan.status == "RUNNING")
        failed_scans = count(Scan, Scan.status == "FAILED")
        passed_verifications = count(VerificationRun, VerificationRun.status == "PASSED")
        failed_verifications = count(VerificationRun, VerificationRun.status.in_(["FAILED", "TIMED_OUT", "ERROR"]))
        open_prs = count(PullRequest, PullRequest.status == "OPEN")
        pending_notifications = int(session.scalar(
            select(func.count()).select_from(Notification).where(Notification.user_id == user_id, Notification.status == "PENDING")
        ) or 0)

    lines = [
        "# HELP patchpilot_repositories Repositories owned by the authenticated user.",
        "# TYPE patchpilot_repositories gauge",
        f"patchpilot_repositories {repositories}",
        "# HELP patchpilot_open_findings Open findings in owned repositories.",
        "# TYPE patchpilot_open_findings gauge",
        f"patchpilot_open_findings {open_findings}",
        "# HELP patchpilot_scans_queued Scans waiting for a worker.",
        "# TYPE patchpilot_scans_queued gauge",
        f"patchpilot_scans_queued {queued_scans}",
        "# HELP patchpilot_scans_running Scans currently executing.",
        "# TYPE patchpilot_scans_running gauge",
        f"patchpilot_scans_running {running_scans}",
        "# HELP patchpilot_scans_failed Failed scans in owned repositories.",
        "# TYPE patchpilot_scans_failed gauge",
        f"patchpilot_scans_failed {failed_scans}",
        "# HELP patchpilot_verifications_passed Passed verification runs in owned repositories.",
        "# TYPE patchpilot_verifications_passed gauge",
        f"patchpilot_verifications_passed {passed_verifications}",
        "# HELP patchpilot_verifications_failed Failed or timed-out verification runs in owned repositories.",
        "# TYPE patchpilot_verifications_failed gauge",
        f"patchpilot_verifications_failed {failed_verifications}",
        "# HELP patchpilot_pull_requests_open Open pull requests created by PatchPilot.",
        "# TYPE patchpilot_pull_requests_open gauge",
        f"patchpilot_pull_requests_open {open_prs}",
        "# HELP patchpilot_notifications_pending Notifications awaiting webhook delivery for this user.",
        "# TYPE patchpilot_notifications_pending gauge",
        f"patchpilot_notifications_pending {pending_notifications}",
    ]
    return "\n".join(lines) + "\n"
