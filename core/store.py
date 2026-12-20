from __future__ import annotations

import hashlib
import hmac
import json
import os
import secrets
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

from sqlalchemy import Select, case, func, select

from .config import get_settings
from .db import db_session, ensure_db
from .models import AuditEvent, AuthSession, Finding, MaintenancePolicy, Notification, Repository, Scan, User

_LOGIN_ATTEMPTS: dict[str, list[datetime]] = {}


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _as_utc(dt: datetime | None) -> datetime | None:
    if dt is None:
        return None
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def _new_id(prefix: str) -> str:
    return f"{prefix}_{uuid.uuid4().hex[:16]}"


def _dt(value: datetime | None) -> str | None:
    return value.isoformat() if value else None


def _hash_token(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def _hash_password(password: str) -> str:
    salt = secrets.token_bytes(16)
    dk = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, 200_000)
    return "pbkdf2_sha256$200000$" + salt.hex() + "$" + dk.hex()


def verify_password(password: str, stored: str) -> bool:
    try:
        scheme, iterations, salt_hex, hash_hex = stored.split("$", 3)
        if scheme != "pbkdf2_sha256":
            return False
        dk = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), bytes.fromhex(salt_hex), int(iterations))
        return hmac.compare_digest(dk.hex(), hash_hex)
    except Exception:
        return False


# --- Auth / users ---

def list_users_count(db_path: str | Path | None = None) -> int:
    with db_session(db_path) as session:
        return int(session.scalar(select(func.count()).select_from(User)) or 0)


def create_user(email: str, password: str, role: str = "user", db_path: str | Path | None = None) -> dict[str, Any]:
    email_n = email.strip().lower()
    if not email_n or "@" not in email_n:
        raise ValueError("Valid email is required.")
    if len(password) < 8:
        raise ValueError("Password must be at least 8 characters.")
    with db_session(db_path) as session:
        existing = session.scalar(select(User).where(User.email == email_n))
        if existing:
            raise ValueError("Email already registered.")
        user = User(id=_new_id("usr"), email=email_n, password_hash=_hash_password(password), role=role)
        session.add(user)
        session.flush()
        return _user_dict(user)


def authenticate_user(email: str, password: str, db_path: str | Path | None = None) -> dict[str, Any] | None:
    email_n = email.strip().lower()
    with db_session(db_path) as session:
        user = session.scalar(select(User).where(User.email == email_n, User.is_active == True))  # noqa: E712
        if not user or not verify_password(password, user.password_hash):
            return None
        return _user_dict(user)


def create_auth_session(user_id: str, ttl_hours: int | None = None, db_path: str | Path | None = None) -> dict[str, Any]:
    token = secrets.token_urlsafe(48)
    now = _now()
    if ttl_hours is None:
        try:
            ttl_hours = get_settings().auth_session_ttl_hours
        except Exception:
            ttl_hours = 24 * 7
    with db_session(db_path) as session:
        user = session.get(User, user_id)
        if not user or not user.is_active:
            raise KeyError("User not found")
        rec = AuthSession(
            id=_new_id("sess"),
            user_id=user_id,
            token_hash=_hash_token(token),
            created_at=now,
            expires_at=now + timedelta(hours=ttl_hours),
        )
        session.add(rec)
    return {"token": token, "expires_at": rec.expires_at.isoformat(), "user_id": user_id, "session_id": rec.id}


def get_user_by_token(token: str, db_path: str | Path | None = None) -> dict[str, Any] | None:
    if not token:
        return None
    token_hash = _hash_token(token)
    now = _now()
    with db_session(db_path) as session:
        rec = session.scalar(select(AuthSession).where(AuthSession.token_hash == token_hash))
        expires_at = _as_utc(rec.expires_at) if rec else None
        if not rec or rec.revoked_at is not None or (expires_at and expires_at <= now):
            return None
        user = session.get(User, rec.user_id)
        if not user or not user.is_active:
            return None
        return _user_dict(user)


def revoke_token(token: str, db_path: str | Path | None = None) -> bool:
    token_hash = _hash_token(token)
    with db_session(db_path) as session:
        rec = session.scalar(select(AuthSession).where(AuthSession.token_hash == token_hash))
        if not rec:
            return False
        rec.revoked_at = _now()
        return True


def revoke_user_sessions(user_id: str, db_path: str | Path | None = None) -> int:
    now = _now()
    with db_session(db_path) as session:
        rows = session.scalars(select(AuthSession).where(AuthSession.user_id == user_id, AuthSession.revoked_at.is_(None))).all()
        for r in rows:
            r.revoked_at = now
        return len(rows)


def check_login_rate_limit(key: str) -> None:
    settings = get_settings()
    now = _now()
    window = timedelta(seconds=settings.login_rate_limit_window_seconds)
    cutoff = now - window
    attempts = [t for t in _LOGIN_ATTEMPTS.get(key, []) if t > cutoff]
    if len(attempts) >= settings.login_rate_limit_max_attempts:
        raise PermissionError("Too many login attempts. Try again later.")
    attempts.append(now)
    _LOGIN_ATTEMPTS[key] = attempts


def check_rate_limit_key(key: str, window_seconds: int, max_attempts: int, message: str = "Too many attempts. Try again later.") -> None:
    now = _now()
    cutoff = now - timedelta(seconds=max(1, int(window_seconds)))
    attempts = [t for t in _LOGIN_ATTEMPTS.get(key, []) if t > cutoff]
    attempts = attempts[-max(0, int(max_attempts) + 5):]
    if len(attempts) >= max(1, int(max_attempts)):
        _LOGIN_ATTEMPTS[key] = attempts
        raise PermissionError(message)
    attempts.append(now)
    _LOGIN_ATTEMPTS[key] = attempts


def clear_login_rate_limit(key: str) -> None:
    _LOGIN_ATTEMPTS.pop(key, None)


def reset_login_rate_limits_for_tests() -> None:
    _LOGIN_ATTEMPTS.clear()


def _user_dict(user: User) -> dict[str, Any]:
    return {"id": user.id, "email": user.email, "role": user.role, "is_active": user.is_active, "created_at": _dt(user.created_at)}


# --- Audit ---

def record_audit_event(
    action: str,
    resource_type: str,
    resource_id: str | None = None,
    actor_user_id: str | None = None,
    detail: dict[str, Any] | None = None,
    ip_address: str | None = None,
    db_path: str | Path | None = None,
) -> None:
    with db_session(db_path) as session:
        session.add(AuditEvent(
            id=_new_id("aud"),
            actor_user_id=actor_user_id,
            action=action,
            resource_type=resource_type,
            resource_id=resource_id,
            detail_json=detail or {},
            ip_address=ip_address,
        ))


def list_audit_events(
    *,
    actor_user_id: str | None = None,
    action: str | None = None,
    resource_type: str | None = None,
    limit: int = 100,
    offset: int = 0,
    db_path: str | Path | None = None,
) -> dict[str, Any]:
    with db_session(db_path) as session:
        stmt = select(AuditEvent)
        if actor_user_id:
            stmt = stmt.where(AuditEvent.actor_user_id == actor_user_id)
        if action:
            stmt = stmt.where(AuditEvent.action == action)
        if resource_type:
            stmt = stmt.where(AuditEvent.resource_type == resource_type)
        total = session.scalar(select(func.count()).select_from(stmt.subquery())) or 0
        rows = session.scalars(stmt.order_by(AuditEvent.created_at.desc()).limit(max(1, min(limit, 200))).offset(max(0, offset))).all()
        return {"total": total, "limit": limit, "offset": offset, "items": [_audit_dict(r) for r in rows]}


def prune_audit_events(retention_days: int | None = None, db_path: str | Path | None = None) -> int:
    settings = get_settings()
    days = retention_days if retention_days is not None else settings.audit_retention_days
    cutoff = _now() - timedelta(days=max(1, int(days)))
    with db_session(db_path) as session:
        rows = session.scalars(select(AuditEvent).where(AuditEvent.created_at < cutoff)).all()
        n = len(rows)
        for r in rows:
            session.delete(r)
        return n


def _audit_dict(r: AuditEvent) -> dict[str, Any]:
    return {
        "id": r.id, "created_at": _dt(r.created_at), "actor_user_id": r.actor_user_id,
        "action": r.action, "resource_type": r.resource_type, "resource_id": r.resource_id,
        "detail": r.detail_json or {}, "ip_address": r.ip_address,
    }


# --- Repositories ---

def create_repository(name: str, path: str, owner_id: str, db_path: str | Path | None = None) -> dict[str, Any]:
    repo_path = str(Path(path).expanduser().resolve())
    now = _now()
    with db_session(db_path) as session:
        owner = session.get(User, owner_id)
        if not owner:
            raise KeyError("Owner not found")
        repo = Repository(id=_new_id("repo"), owner_id=owner_id, name=name, path=repo_path, created_at=now, updated_at=now, metadata_json={})
        session.add(repo)
        session.flush()
        return _repo_dict(repo)


def list_repositories(owner_id: str | None = None, db_path: str | Path | None = None) -> list[dict[str, Any]]:
    with db_session(db_path) as session:
        stmt = select(Repository).order_by(Repository.updated_at.desc(), Repository.created_at.desc())
        if owner_id:
            stmt = stmt.where(Repository.owner_id == owner_id)
        rows = session.scalars(stmt).all()
        return [_repo_dict(r) for r in rows]


def get_repository(repo_id: str, owner_id: str | None = None, db_path: str | Path | None = None) -> dict[str, Any] | None:
    with db_session(db_path) as session:
        repo = session.get(Repository, repo_id)
        if not repo:
            return None
        if owner_id and repo.owner_id != owner_id:
            return None
        return _repo_dict(repo)


def delete_repository(repo_id: str, owner_id: str | None = None, db_path: str | Path | None = None) -> bool:
    with db_session(db_path) as session:
        repo = session.get(Repository, repo_id)
        if not repo:
            return False
        if owner_id and repo.owner_id != owner_id:
            return False
        session.delete(repo)
        return True


def _repo_dict(r: Repository) -> dict[str, Any]:
    return {
        "id": r.id, "owner_id": r.owner_id, "name": r.name, "path": r.path,
        "created_at": _dt(r.created_at), "updated_at": _dt(r.updated_at),
        "last_scanned_at": _dt(r.last_scanned_at), "last_scan_id": r.last_scan_id,
        "scan_schedule_enabled": bool(getattr(r, "scan_schedule_enabled", False)),
        "scan_interval_hours": int(getattr(r, "scan_interval_hours", 24) or 24),
        "last_scheduled_scan_at": _dt(getattr(r, "last_scheduled_scan_at", None)),
        "metadata": r.metadata_json or {},
    }


# --- Scans ---

def create_scan(repository_id: str, requested_by_user_id: str | None = None, params: dict[str, Any] | None = None, db_path: str | Path | None = None) -> dict[str, Any]:
    now = _now()
    with db_session(db_path) as session:
        repo = session.get(Repository, repository_id)
        if not repo:
            raise KeyError("Repository not found")
        scan = Scan(
            id=_new_id("scan"), repository_id=repository_id, requested_by_user_id=requested_by_user_id,
            status="QUEUED", started_at=now, updated_at=now, params_json=params or {}, inventory_json={}, findings_summary_json={},
        )
        session.add(scan)
        session.flush()
        return _scan_dict(scan)


def mark_scan_running(scan_id: str, worker_id: str | None = None, db_path: str | Path | None = None) -> None:
    now = _now()
    with db_session(db_path) as session:
        scan = session.get(Scan, scan_id)
        if scan:
            scan.status = "RUNNING"
            scan.claimed_at = scan.claimed_at or now
            scan.heartbeat_at = now
            scan.updated_at = now
            scan.worker_id = worker_id
            scan.attempt_count = (scan.attempt_count or 0) + 1


# --- Notifications (Milestone 12) ---

SEVERITY_RANK = {"INFO": 0, "LOW": 1, "MEDIUM": 2, "HIGH": 3, "CRITICAL": 4}


def _notification_dict(r: Notification) -> dict[str, Any]:
    return {
        "id": r.id, "repository_id": r.repository_id, "user_id": r.user_id,
        "event_type": r.event_type, "severity": r.severity, "title": r.title or "",
        "body": r.body or "", "payload": r.payload_json or {}, "status": r.status,
        "error_detail": r.error_detail or "", "delivered_at": _dt(r.delivered_at),
        "created_at": _dt(r.created_at), "metadata": r.metadata_json or {},
    }


def _add_notification(
    session,
    repository_id: str,
    user_id: str | None,
    event_type: str,
    severity: str | None,
    title: str,
    body: str,
    payload: dict[str, Any] | None = None,
) -> Notification | None:
    """Create a notification when a maintenance policy opts in.

    Returns None when no policy exists or the event severity is below the
    policy threshold. Webhook-backed policies start PENDING dispatch;
    recorded-only policies are stored as RECORDED.
    """
    policy = session.scalar(select(MaintenancePolicy).where(MaintenancePolicy.repository_id == repository_id))
    if not policy:
        return None
    effective = (severity or "INFO").upper()
    if policy.notify_min_severity:
        if SEVERITY_RANK.get(effective, 0) < SEVERITY_RANK.get(str(policy.notify_min_severity).upper(), 0):
            return None
    status = "PENDING" if (policy.webhook_enabled and policy.webhook_url_encrypted) else "RECORDED"
    rec = Notification(
        id=_new_id("ntf"), repository_id=repository_id, user_id=user_id,
        event_type=event_type, severity=effective, title=title[:500], body=body[:2000],
        payload_json=payload or {}, status=status, created_at=_now(),
    )
    session.add(rec)
    session.flush()
    return rec


def record_notification_event(
    repository_id: str,
    event_type: str,
    *,
    severity: str | None = None,
    title: str = "",
    body: str = "",
    payload: dict[str, Any] | None = None,
    user_id: str | None = None,
    db_path: str | Path | None = None,
) -> dict[str, Any] | None:
    with db_session(db_path) as session:
        repo = session.get(Repository, repository_id)
        if not repo:
            return None
        rec = _add_notification(session, repository_id, user_id or repo.owner_id, event_type, severity, title, body, payload)
        return _notification_dict(rec) if rec else None


def _max_severity(summary: dict[str, Any]) -> str:
    by_severity = summary.get("by_severity") or {}
    best = "INFO"
    for sev, count in by_severity.items():
        if int(count or 0) > 0 and SEVERITY_RANK.get(str(sev).upper(), 0) > SEVERITY_RANK.get(best, 0):
            best = str(sev).upper()
    return best


def complete_scan(scan_id: str, *, inventory: dict[str, Any], findings_report: dict[str, Any], db_path: str | Path | None = None) -> dict[str, Any]:
    now = _now()
    with db_session(db_path) as session:
        scan = session.get(Scan, scan_id)
        if not scan:
            raise KeyError("Scan not found")
        repo = session.get(Repository, scan.repository_id)
        scan.status = "COMPLETED"
        scan.completed_at = now
        scan.updated_at = now
        scan.heartbeat_at = now
        scan.files_inspected = int(inventory.get("files_inspected", 0))
        scan.truncated = bool(inventory.get("truncated"))
        scan.inventory_json = inventory
        scan.findings_summary_json = findings_report.get("summary", {})
        scan.error = None
        if repo:
            repo.last_scanned_at = now
            repo.last_scan_id = scan_id
            repo.updated_at = now
        _upsert_findings(session, scan.repository_id, scan_id, findings_report.get("findings", []), now)
        _summary = findings_report.get("summary", {}) or {}
        _add_notification(
            session, scan.repository_id, repo.owner_id if repo else scan.requested_by_user_id,
            "scan.completed", _max_severity(_summary),
            f"Scan completed for {_summary.get('total', 0)} finding(s)",
            f"Scan {scan_id} completed with {(_summary.get('by_status') or {}).get('OPEN', 0)} open finding(s).",
            {"scan_id": scan_id, "summary": _summary},
        )
        session.flush()
        return _scan_dict(scan)


def fail_scan(scan_id: str, error: str, db_path: str | Path | None = None) -> dict[str, Any]:
    now = _now()
    with db_session(db_path) as session:
        scan = session.get(Scan, scan_id)
        if not scan:
            raise KeyError("Scan not found")
        scan.status = "FAILED"
        scan.completed_at = now
        scan.updated_at = now
        scan.heartbeat_at = now
        scan.error = str(error)[:2000]
        repo = session.get(Repository, scan.repository_id)
        if repo:
            repo.updated_at = now
        _add_notification(
            session, scan.repository_id, repo.owner_id if repo else scan.requested_by_user_id,
            "scan.failed", "HIGH",
            "Scan failed",
            f"Scan {scan_id} failed: {str(error)[:300]}",
            {"scan_id": scan_id, "error": str(error)[:500]},
        )
        session.flush()
        return _scan_dict(scan)


def _upsert_findings(session, repository_id: str, scan_id: str, findings: list[dict[str, Any]], now: datetime) -> None:
    seen_keys: set[str] = set()
    for f in findings:
        key = str(f.get("finding_id") or "")
        if not key:
            continue
        seen_keys.add(key)
        existing = session.scalar(select(Finding).where(Finding.repository_id == repository_id, Finding.finding_key == key))
        status = "OPEN"
        first_detected = now
        if existing:
            first_detected = existing.first_detected_at
            status = "DISMISSED" if existing.status == "DISMISSED" else "OPEN"
            existing.category = f.get("category", existing.category)
            existing.title = f.get("title", existing.title)
            existing.description = f.get("description", existing.description)
            existing.affected_component = f.get("affected_component", existing.affected_component)
            existing.ecosystem = f.get("ecosystem")
            existing.installed_version = f.get("installed_version")
            existing.target_version = f.get("target_version")
            existing.severity = f.get("severity", existing.severity)
            existing.confidence = f.get("confidence", existing.confidence)
            existing.evidence_json = f.get("evidence", [])
            existing.source_files_json = f.get("source_files", [])
            existing.explanation = f.get("explanation", "")
            existing.recommended_action = f.get("recommended_action", "")
            existing.verification_status = f.get("verification_status", "NOT_RUN")
            existing.last_detected_at = now
            existing.status = status
            existing.advisory_ids_json = f.get("advisory_ids", [])
            existing.tags_json = f.get("tags", [])
            existing.latest_scan_id = scan_id
            existing.raw_json = f
        else:
            session.add(Finding(
                id=_new_id("fnd"), repository_id=repository_id, finding_key=key,
                category=f.get("category", "MAINTENANCE_RISK"), title=f.get("title", ""),
                description=f.get("description", ""), affected_component=f.get("affected_component", ""),
                ecosystem=f.get("ecosystem"), installed_version=f.get("installed_version"),
                target_version=f.get("target_version"), severity=f.get("severity", "INFO"),
                confidence=f.get("confidence", "LOW"), evidence_json=f.get("evidence", []),
                source_files_json=f.get("source_files", []), explanation=f.get("explanation", ""),
                recommended_action=f.get("recommended_action", ""), verification_status=f.get("verification_status", "NOT_RUN"),
                first_detected_at=first_detected, last_detected_at=now, status=status,
                advisory_ids_json=f.get("advisory_ids", []), tags_json=f.get("tags", []),
                latest_scan_id=scan_id, raw_json=f,
            ))

    open_findings = session.scalars(select(Finding).where(Finding.repository_id == repository_id, Finding.status == "OPEN")).all()
    for f in open_findings:
        if f.finding_key not in seen_keys:
            f.status = "RESOLVED"
            f.last_detected_at = now
            f.latest_scan_id = scan_id


def list_scans(repository_id: str, limit: int = 20, db_path: str | Path | None = None) -> list[dict[str, Any]]:
    with db_session(db_path) as session:
        rows = session.scalars(
            select(Scan).where(Scan.repository_id == repository_id).order_by(Scan.started_at.desc()).limit(max(1, min(limit, 100)))
        ).all()
        return [_scan_dict(r) for r in rows]


def get_scan(scan_id: str, db_path: str | Path | None = None) -> dict[str, Any] | None:
    with db_session(db_path) as session:
        row = session.get(Scan, scan_id)
        return _scan_dict(row) if row else None


def _scan_dict(r: Scan) -> dict[str, Any]:
    return {
        "id": r.id, "repository_id": r.repository_id, "requested_by_user_id": r.requested_by_user_id,
        "status": r.status, "started_at": _dt(r.started_at), "updated_at": _dt(r.updated_at),
        "claimed_at": _dt(r.claimed_at), "heartbeat_at": _dt(r.heartbeat_at), "completed_at": _dt(r.completed_at),
        "worker_id": r.worker_id, "attempt_count": r.attempt_count, "max_attempts": r.max_attempts,
        "files_inspected": r.files_inspected, "truncated": bool(r.truncated),
        "params": r.params_json or {},
        "inventory": r.inventory_json or {}, "findings_summary": r.findings_summary_json or {},
        "error": r.error,
    }


# --- Findings ---

def list_findings(
    repository_id: str, *, status: str | None = None, severity: str | None = None, category: str | None = None,
    q: str | None = None, limit: int = 100, offset: int = 0, db_path: str | Path | None = None,
) -> dict[str, Any]:
    with db_session(db_path) as session:
        stmt = select(Finding).where(Finding.repository_id == repository_id)
        stmt = _apply_finding_filters(stmt, status=status, severity=severity, category=category, q=q)
        count_stmt = select(func.count()).select_from(stmt.subquery())
        total = session.scalar(count_stmt) or 0
        severity_order = case(
            (Finding.severity == "CRITICAL", 0),
            (Finding.severity == "HIGH", 1),
            (Finding.severity == "MEDIUM", 2),
            (Finding.severity == "LOW", 3),
            (Finding.severity == "INFO", 4),
            else_=5,
        )
        stmt = stmt.order_by(severity_order, Finding.last_detected_at.desc()).limit(max(1, min(limit, 200))).offset(max(0, offset))
        rows = session.scalars(stmt).all()
        return {"total": total, "limit": limit, "offset": offset, "items": [_finding_dict(r) for r in rows]}


def _apply_finding_filters(stmt: Select, *, status=None, severity=None, category=None, q=None):
    if status:
        stmt = stmt.where(Finding.status == status)
    if severity:
        stmt = stmt.where(Finding.severity == severity)
    if category:
        stmt = stmt.where(Finding.category == category)
    if q:
        like = f"%{q}%"
        stmt = stmt.where((Finding.title.ilike(like)) | (Finding.description.ilike(like)) | (Finding.affected_component.ilike(like)))
    return stmt


def get_finding(repository_id: str, finding_key: str, db_path: str | Path | None = None) -> dict[str, Any] | None:
    with db_session(db_path) as session:
        row = session.scalar(select(Finding).where(Finding.repository_id == repository_id, Finding.finding_key == finding_key))
        return _finding_dict(row) if row else None


def _finding_dict(r: Finding) -> dict[str, Any]:
    return {
        "id": r.id, "repository_id": r.repository_id, "finding_key": r.finding_key,
        "category": r.category, "title": r.title, "description": r.description,
        "affected_component": r.affected_component, "ecosystem": r.ecosystem,
        "installed_version": r.installed_version, "target_version": r.target_version,
        "severity": r.severity, "confidence": r.confidence,
        "evidence": r.evidence_json or [], "source_files": r.source_files_json or [],
        "explanation": r.explanation, "recommended_action": r.recommended_action,
        "verification_status": r.verification_status,
        "first_detected_at": _dt(r.first_detected_at), "last_detected_at": _dt(r.last_detected_at),
        "status": r.status, "advisory_ids": r.advisory_ids_json or [], "tags": r.tags_json or [],
        "latest_scan_id": r.latest_scan_id,
    }


# --- Dashboard ---

def get_dashboard_summary(owner_id: str | None = None, db_path: str | Path | None = None) -> dict[str, Any]:
    with db_session(db_path) as session:
        repo_stmt = select(Repository)
        if owner_id:
            repo_stmt = repo_stmt.where(Repository.owner_id == owner_id)
        repos = session.scalars(repo_stmt).all()
        repo_ids = [r.id for r in repos]
        if not repo_ids:
            return {"repositories": 0, "scans": 0, "open_findings": 0, "resolved_findings": 0,
                    "open_by_severity": {s: 0 for s in ["CRITICAL", "HIGH", "MEDIUM", "LOW", "INFO"]}, "recent_scans": []}
        scans_count = session.scalar(select(func.count()).select_from(Scan).where(Scan.repository_id.in_(repo_ids))) or 0
        open_findings = session.scalar(select(func.count()).select_from(Finding).where(Finding.repository_id.in_(repo_ids), Finding.status == "OPEN")) or 0
        resolved_findings = session.scalar(select(func.count()).select_from(Finding).where(Finding.repository_id.in_(repo_ids), Finding.status == "RESOLVED")) or 0
        sev_rows = session.execute(
            select(Finding.severity, func.count()).where(Finding.repository_id.in_(repo_ids), Finding.status == "OPEN").group_by(Finding.severity)
        ).all()
        by_severity = {s: 0 for s in ["CRITICAL", "HIGH", "MEDIUM", "LOW", "INFO"]}
        for sev, c in sev_rows:
            by_severity[sev] = c
        recent = session.scalars(select(Scan).where(Scan.repository_id.in_(repo_ids)).order_by(Scan.started_at.desc()).limit(10)).all()
        repo_name_by_id = {r.id: r.name for r in repos}
        return {
            "repositories": len(repo_ids), "scans": scans_count,
            "open_findings": open_findings, "resolved_findings": resolved_findings,
            "open_by_severity": by_severity,
            "recent_scans": [{
                "id": s.id, "repository_id": s.repository_id, "repository_name": repo_name_by_id.get(s.repository_id, ""),
                "status": s.status, "started_at": _dt(s.started_at), "completed_at": _dt(s.completed_at),
                "findings_summary": s.findings_summary_json or {},
            } for s in recent],
        }

# --- Durable scan jobs ---


def claim_next_queued_scan(worker_id: str, db_path: str | Path | None = None) -> dict[str, Any] | None:
    now = _now()
    with db_session(db_path) as session:
        scan = session.scalar(
            select(Scan).where(Scan.status == "QUEUED").order_by(Scan.started_at.asc()).limit(1).with_for_update(skip_locked=True)
        ) if session.bind and session.bind.dialect.name != "sqlite" else session.scalar(
            select(Scan).where(Scan.status == "QUEUED").order_by(Scan.started_at.asc()).limit(1)
        )
        if not scan:
            return None
        # SQLite has no SKIP LOCKED; single-process worker is fine. On other
        # engines the row is locked; on SQLite re-check the status before
        # claiming so a concurrent claim cannot double-process a scan.
        if scan.status != "QUEUED":
            return None
        from sqlalchemy import update as _update

        result = session.execute(
            _update(Scan)
            .where(Scan.id == scan.id, Scan.status == "QUEUED")
            .values(
                status="RUNNING",
                claimed_at=now,
                heartbeat_at=now,
                updated_at=now,
                worker_id=worker_id,
                attempt_count=Scan.attempt_count + 1,
            )
        )
        if not result.rowcount:
            return None
        session.flush()
        session.refresh(scan)
        repo = session.get(Repository, scan.repository_id)
        return {
            "scan_id": scan.id,
            "repository_id": scan.repository_id,
            "repo_path": repo.path if repo else None,
            "requested_by_user_id": scan.requested_by_user_id,
            "attempt_count": scan.attempt_count,
            "params": scan.params_json or {},
        }


def heartbeat_scan(scan_id: str, worker_id: str, db_path: str | Path | None = None) -> None:
    now = _now()
    with db_session(db_path) as session:
        scan = session.get(Scan, scan_id)
        if scan and scan.status == "RUNNING" and scan.worker_id == worker_id:
            scan.heartbeat_at = now
            scan.updated_at = now


def recover_stale_scans(stale_minutes: int | None = None, db_path: str | Path | None = None) -> int:
    settings = get_settings()
    minutes = stale_minutes if stale_minutes is not None else settings.scan_job_stale_minutes
    cutoff = _now() - timedelta(minutes=max(1, int(minutes)))
    recovered = 0
    with db_session(db_path) as session:
        rows = session.scalars(select(Scan).where(Scan.status == "RUNNING")).all()
        for scan in rows:
            hb = _as_utc(scan.heartbeat_at) or _as_utc(scan.claimed_at) or _as_utc(scan.updated_at) or _as_utc(scan.started_at)
            if hb and hb > cutoff:
                continue
            if (scan.attempt_count or 0) < (scan.max_attempts or 1):
                scan.status = "QUEUED"
                scan.worker_id = None
                scan.error = "Recovered stale running scan for retry."
                scan.updated_at = _now()
            else:
                scan.status = "FAILED"
                scan.completed_at = _now()
                scan.updated_at = _now()
                scan.error = "Scan interrupted and exceeded retry attempts."
            recovered += 1
    return recovered


def requeue_interrupted_scans_on_startup(db_path: str | Path | None = None) -> int:
    """On startup, RUNNING scans have no live worker; requeue/fail them."""
    now = _now()
    count = 0
    with db_session(db_path) as session:
        rows = session.scalars(select(Scan).where(Scan.status.in_(["RUNNING", "QUEUED"]))).all()
        for scan in rows:
            # QUEUED scans are fine; RUNNING scans were interrupted by restart.
            if scan.status == "RUNNING":
                if (scan.attempt_count or 0) < (scan.max_attempts or 1):
                    scan.status = "QUEUED"
                    scan.worker_id = None
                    scan.error = "Requeued after server restart."
                else:
                    scan.status = "FAILED"
                    scan.completed_at = now
                    scan.error = "Interrupted by server restart; retry limit reached."
                scan.updated_at = now
                count += 1
    return count
