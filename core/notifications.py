from __future__ import annotations

import ipaddress
import json
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

import httpx
from sqlalchemy import select

from .crypto import decrypt_secret, encrypt_secret
from .db import db_session
from .models import MaintenancePolicy, Notification, Repository
from .store import SEVERITY_RANK, _new_id, _notification_dict, _now


WEBHOOK_KEEP = object()
WEBHOOK_CLEAR = object()
WEBHOOK_TIMEOUT_SECONDS = 10.0


def validate_webhook_url(url: str) -> str:
    parsed = urlparse(url)
    scheme = (parsed.scheme or "").lower()
    host = (parsed.hostname or "").lower()
    if not host:
        raise ValueError("Webhook URL must include a host.")
    if parsed.username or parsed.password:
        raise ValueError("Webhook URLs with embedded credentials are not allowed.")
    is_dev_loopback_http = scheme == "http" and host in {"localhost", "127.0.0.1", "::1"}
    if scheme != "https" and not is_dev_loopback_http:
        raise ValueError("Webhook URL must use HTTPS (HTTP is allowed only for localhost development).")
    try:
        ip = ipaddress.ip_address(host)
    except ValueError:
        ip = None
    if ip is not None and not (ip.is_loopback and is_dev_loopback_http):
        if ip.is_private or ip.is_reserved or ip.is_multicast or ip.is_loopback:
            raise ValueError("Webhook URL host must not be a private, loopback, or reserved IP address.")
    return url


def _policy_dict(repo_id: str, policy: MaintenancePolicy | None) -> dict[str, Any]:
    if not policy:
        return {
            "repository_id": repo_id, "has_policy": False, "notify_min_severity": None,
            "webhook_enabled": False, "has_webhook_url": False, "webhook_host": None,
        }
    host_label: str | None = None
    if policy.webhook_url_encrypted:
        try:
            parsed = urlparse(decrypt_secret(policy.webhook_url_encrypted) or "")
            host_label = f"{parsed.scheme}://{parsed.hostname or ''}" + (f":{parsed.port}" if parsed.port else "")
        except Exception:
            host_label = None
    return {
        "repository_id": repo_id, "has_policy": True,
        "notify_min_severity": policy.notify_min_severity,
        "webhook_enabled": bool(policy.webhook_enabled),
        "has_webhook_url": bool(policy.webhook_url_encrypted),
        "webhook_host": host_label,
    }


def set_maintenance_policy(
    repository_id: str,
    *,
    notify_min_severity: str | None,
    webhook_enabled: bool,
    webhook_url: Any = WEBHOOK_KEEP,
    db_path: str | Path | None = None,
) -> dict[str, Any]:
    if notify_min_severity is not None:
        notify_min_severity = str(notify_min_severity).upper()
        if notify_min_severity not in SEVERITY_RANK:
            raise ValueError("notify_min_severity must be one of CRITICAL, HIGH, MEDIUM, LOW, INFO.")
    cleaned_url: str | None = None
    if webhook_url is not WEBHOOK_KEEP and webhook_url is not WEBHOOK_CLEAR and webhook_url is not None:
        cleaned_url = validate_webhook_url(str(webhook_url).strip())
    with db_session(db_path) as session:
        repo = session.get(Repository, repository_id)
        if not repo:
            raise KeyError("Repository not found")
        policy = session.scalar(select(MaintenancePolicy).where(MaintenancePolicy.repository_id == repository_id))
        now = _now()
        if policy is None:
            policy = MaintenancePolicy(id=_new_id("pol"), repository_id=repository_id, created_at=now, updated_at=now, metadata_json={})
            session.add(policy)
        policy.notify_min_severity = notify_min_severity
        policy.webhook_enabled = bool(webhook_enabled)
        if webhook_url is WEBHOOK_CLEAR:
            policy.webhook_url_encrypted = None
        elif cleaned_url:
            policy.webhook_url_encrypted = encrypt_secret(cleaned_url)
        policy.updated_at = now
        session.flush()
        return _policy_dict(repository_id, policy)


def get_maintenance_policy(repository_id: str, db_path: str | Path | None = None) -> dict[str, Any]:
    with db_session(db_path) as session:
        if not session.get(Repository, repository_id):
            raise KeyError("Repository not found")
        policy = session.scalar(select(MaintenancePolicy).where(MaintenancePolicy.repository_id == repository_id))
        return _policy_dict(repository_id, policy)


def list_notifications(
    repository_id: str,
    user_id: str,
    *,
    limit: int = 50,
    offset: int = 0,
    db_path: str | Path | None = None,
) -> dict[str, Any]:
    with db_session(db_path) as session:
        stmt = select(Notification).where(Notification.repository_id == repository_id, Notification.user_id == user_id)
        total = len(session.scalars(stmt).all())
        rows = session.scalars(
            stmt.order_by(Notification.created_at.desc()).limit(max(1, min(limit, 200))).offset(max(0, offset))
        ).all()
        return {"total": total, "limit": limit, "offset": offset, "items": [_notification_dict(r) for r in rows]}


def dispatch_notification(
    notification_id: str,
    *,
    db_path: str | Path | None = None,
    transport: httpx.BaseTransport | None = None,
) -> dict[str, Any] | None:
    """Dispatch one notification to its repository webhook, if configured.

    Notifications without a webhook become RECORDED (in-app only). Delivery
    failures are stored on the record and never raised to callers.
    """
    with db_session(db_path) as session:
        rec = session.get(Notification, notification_id)
        if not rec:
            return None
        policy = session.scalar(select(MaintenancePolicy).where(MaintenancePolicy.repository_id == rec.repository_id))
        url = decrypt_secret(policy.webhook_url_encrypted) if policy and policy.webhook_enabled and policy.webhook_url_encrypted else None
        snapshot = _notification_dict(rec)
        repository_id = rec.repository_id
    if not url:
        with db_session(db_path) as session:
            rec = session.get(Notification, notification_id)
            if rec and rec.status == "PENDING":
                rec.status = "RECORDED"
                session.flush()
            return _notification_dict(rec) if rec else snapshot
    try:
        validate_webhook_url(url)
    except ValueError as exc:
        return _finish_dispatch(notification_id, "FAILED", str(exc), db_path=db_path)
    payload = {
        "notification_id": snapshot["id"],
        "event_type": snapshot["event_type"],
        "severity": snapshot["severity"],
        "title": snapshot["title"],
        "body": snapshot["body"],
        "repository_id": repository_id,
        "payload": snapshot["payload"],
        "created_at": snapshot["created_at"],
    }
    try:
        with httpx.Client(timeout=WEBHOOK_TIMEOUT_SECONDS, transport=transport, follow_redirects=False) as client:
            resp = client.post(url, content=json.dumps(payload), headers={"Content-Type": "application/json", "User-Agent": "PatchPilot"})
    except Exception as exc:
        return _finish_dispatch(notification_id, "FAILED", f"Webhook delivery failed ({type(exc).__name__}).", db_path=db_path)
    if 200 <= resp.status_code < 300:
        return _finish_dispatch(notification_id, "SENT", "", db_path=db_path)
    return _finish_dispatch(notification_id, "FAILED", f"Webhook returned HTTP {resp.status_code}.", db_path=db_path)


def _finish_dispatch(notification_id: str, status: str, error_detail: str, db_path: str | Path | None = None) -> dict[str, Any] | None:
    with db_session(db_path) as session:
        rec = session.get(Notification, notification_id)
        if not rec:
            return None
        rec.status = status
        rec.error_detail = error_detail[:500]
        rec.delivered_at = _now() if status == "SENT" else rec.delivered_at
        session.flush()
        return _notification_dict(rec)


def dispatch_pending_notifications(*, limit: int = 10, db_path: str | Path | None = None, transport: httpx.BaseTransport | None = None) -> dict[str, Any]:
    with db_session(db_path) as session:
        ids = [r.id for r in session.scalars(
            select(Notification).where(Notification.status == "PENDING").order_by(Notification.created_at.asc()).limit(max(1, int(limit)))
        ).all()]
    results = []
    for nid in ids:
        result = dispatch_notification(nid, db_path=db_path, transport=transport)
        if result:
            results.append(result)
    return {"dispatched": len(results), "items": results}
