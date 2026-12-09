from __future__ import annotations

from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

from sqlalchemy import func, select

from .db import db_session
from .models import Finding, Repository, Scan
from .store import _dt, _now, create_scan, record_audit_event


MIN_INTERVAL_HOURS = 1
MAX_INTERVAL_HOURS = 720


def validate_interval_hours(interval_hours: int) -> int:
    interval = int(interval_hours)
    if interval < MIN_INTERVAL_HOURS or interval > MAX_INTERVAL_HOURS:
        raise ValueError(f"Scan interval must be between {MIN_INTERVAL_HOURS} and {MAX_INTERVAL_HOURS} hours.")
    return interval


def _as_utc(value: datetime | None) -> datetime | None:
    if value is None:
        return None
    return value.replace(tzinfo=_now().tzinfo) if value.tzinfo is None else value


def schedule_dict(repo: Repository, *, now: datetime | None = None) -> dict[str, Any]:
    current = now or _now()
    interval = int(getattr(repo, "scan_interval_hours", 24) or 24)
    baseline = _as_utc(getattr(repo, "last_scheduled_scan_at", None)) or _as_utc(repo.last_scanned_at) or _as_utc(repo.created_at)
    next_due = baseline + timedelta(hours=interval) if baseline else None
    return {
        "repository_id": repo.id,
        "enabled": bool(getattr(repo, "scan_schedule_enabled", False)),
        "interval_hours": interval,
        "last_scheduled_scan_at": _dt(getattr(repo, "last_scheduled_scan_at", None)),
        "last_scanned_at": _dt(repo.last_scanned_at),
        "next_due_at": _dt(next_due),
        "due_now": bool(getattr(repo, "scan_schedule_enabled", False) and next_due and current >= next_due),
    }


def set_scan_schedule(
    repository_id: str,
    *,
    enabled: bool,
    interval_hours: int,
    db_path: str | Path | None = None,
) -> dict[str, Any]:
    interval = validate_interval_hours(interval_hours)
    with db_session(db_path) as session:
        repo = session.get(Repository, repository_id)
        if not repo:
            raise KeyError("Repository not found")
        repo.scan_schedule_enabled = bool(enabled)
        repo.scan_interval_hours = interval
        repo.updated_at = _now()
        session.flush()
        return schedule_dict(repo)


def get_scan_schedule(repository_id: str, db_path: str | Path | None = None) -> dict[str, Any] | None:
    with db_session(db_path) as session:
        repo = session.get(Repository, repository_id)
        return schedule_dict(repo) if repo else None


def schedule_due_scans(*, now: datetime | None = None, db_path: str | Path | None = None, limit: int = 20) -> dict[str, Any]:
    """Queue scans for repositories whose schedule is due.

    Due is measured from the last scheduled scan (falling back to the last
    completed scan, then repository creation). Repositories with a scan
    already QUEUED or RUNNING are skipped so scheduling cannot pile up.
    """
    current = now or _now()
    with db_session(db_path) as session:
        repos = session.scalars(
            select(Repository).where(Repository.scan_schedule_enabled == True)  # noqa: E712
        ).all()
        candidates: list[tuple[str, str, int]] = []
        for repo in repos:
            info = schedule_dict(repo, now=current)
            if not info["due_now"]:
                continue
            active = session.scalar(
                select(func.count()).select_from(Scan).where(
                    Scan.repository_id == repo.id, Scan.status.in_(["QUEUED", "RUNNING"])
                )
            ) or 0
            if active:
                continue
            candidates.append((repo.id, repo.owner_id, int(info["interval_hours"])))
    created: list[dict[str, Any]] = []
    for repo_id, owner_id, interval in candidates[: max(1, int(limit))]:
        scan = create_scan(
            repo_id,
            requested_by_user_id=owner_id,
            params={"trigger": "scheduled", "interval_hours": interval},
            db_path=db_path,
        )
        with db_session(db_path) as session:
            repo = session.get(Repository, repo_id)
            if repo:
                repo.last_scheduled_scan_at = current
                repo.updated_at = current
        record_audit_event(
            "scan.queued", "scan", scan["id"], actor_user_id=owner_id,
            detail={"repository_id": repo_id, "trigger": "scheduled", "interval_hours": interval},
            db_path=db_path,
        )
        created.append(scan)
    if created:
        try:
            from .scan_worker import get_scan_worker
            get_scan_worker().wake()
        except Exception:
            pass
    return {"created_count": len(created), "created": created, "checked_at": _dt(current)}


def repository_health_trends(repository_id: str, *, limit: int = 10, db_path: str | Path | None = None) -> dict[str, Any]:
    lim = max(1, min(int(limit), 100))
    with db_session(db_path) as session:
        repo = session.get(Repository, repository_id)
        if not repo:
            raise KeyError("Repository not found")
        scans = session.scalars(
            select(Scan)
            .where(Scan.repository_id == repository_id, Scan.status == "COMPLETED")
            .order_by(Scan.completed_at.desc())
            .limit(lim)
        ).all()
        points = []
        for scan in scans:
            summary = scan.findings_summary_json or {}
            by_status = summary.get("by_status") or {}
            points.append({
                "scan_id": scan.id,
                "completed_at": _dt(scan.completed_at),
                "total": int(summary.get("total") or 0),
                "open": int(by_status.get("OPEN") or 0),
                "by_severity": summary.get("by_severity") or {},
                "by_status": by_status,
                "files_inspected": scan.files_inspected or 0,
            })
        points.reverse()
        current_counts = {sev: 0 for sev in ["CRITICAL", "HIGH", "MEDIUM", "LOW", "INFO"]}
        rows = session.execute(
            select(Finding.severity, func.count())
            .where(Finding.repository_id == repository_id, Finding.status == "OPEN")
            .group_by(Finding.severity)
        ).all()
        for severity, count in rows:
            key = str(severity or "INFO").upper()
            current_counts[key] = int(count or 0)
        delta_open: int | None = None
        if len(points) >= 2:
            delta_open = int(points[-1]["open"]) - int(points[-2]["open"])
        return {
            "repository_id": repository_id,
            "points": points,
            "current_open_by_severity": current_counts,
            "current_open_total": sum(current_counts.values()),
            "delta_open_vs_previous_scan": delta_open,
            "last_scan_id": repo.last_scan_id,
            "last_scanned_at": _dt(repo.last_scanned_at),
        }
