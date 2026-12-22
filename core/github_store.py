from __future__ import annotations

import hashlib
import hmac
import json
import secrets
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

from sqlalchemy import or_, select

from .config import get_settings
from .crypto import decrypt_secret, encrypt_secret
from .db import db_session
from .models import GitHubConnection, GitHubRepoLink, OAuthState, WebhookDelivery
from .store import create_scan, record_audit_event
from .scan_worker import get_scan_worker


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _as_utc(dt: datetime | None) -> datetime | None:
    if dt is None:
        return None
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def _new_id(prefix: str) -> str:
    import uuid
    return f"{prefix}_{uuid.uuid4().hex[:16]}"


def verify_github_webhook_signature(payload: bytes, signature_header: str | None) -> bool:
    settings = get_settings()
    secret = settings.github_webhook_secret
    if not secret:
        return False
    if not signature_header or not signature_header.startswith("sha256="):
        return False
    expected = hmac.new(secret.encode("utf-8"), payload, hashlib.sha256).hexdigest()
    received = signature_header[7:]
    return hmac.compare_digest(expected, received)


def upsert_oauth_state(user_id: str, db_path: str | Path | None = None) -> str:
    state = secrets.token_urlsafe(32)
    now = _now()
    with db_session(db_path) as session:
        # expire old states for user
        old = session.scalars(select(OAuthState).where(OAuthState.user_id == user_id, OAuthState.used_at.is_(None))).all()
        for o in old:
            o.used_at = now
        rec = OAuthState(id=_new_id("ost"), user_id=user_id, provider="github", state=state, created_at=now, expires_at=now + timedelta(minutes=10))
        session.add(rec)
    return state


def consume_oauth_state(state: str, user_id: str, db_path: str | Path | None = None) -> bool:
    now = _now()
    with db_session(db_path) as session:
        rec = session.scalar(select(OAuthState).where(OAuthState.state == state, OAuthState.user_id == user_id))
        if not rec or rec.used_at or rec.expires_at <= now:
            return False
        rec.used_at = now
        return True


def create_or_update_connection(
    *,
    user_id: str,
    provider: str,
    github_user_id: str | None = None,
    github_login: str | None = None,
    installation_id: str | None = None,
    scopes: list[str] | None = None,
    permissions: dict[str, Any] | None = None,
    access_token: str | None = None,
    refresh_token: str | None = None,
    token_expires_at: datetime | None = None,
    status: str = "active",
    metadata: dict[str, Any] | None = None,
    db_path: str | Path | None = None,
) -> dict[str, Any]:
    now = _now()
    with db_session(db_path) as session:
        rec = session.scalar(select(GitHubConnection).where(GitHubConnection.user_id == user_id, GitHubConnection.provider == provider))
        if rec is None:
            rec = GitHubConnection(id=_new_id("ghc"), user_id=user_id, provider=provider, created_at=now)
            session.add(rec)
        rec.github_user_id = github_user_id
        rec.github_login = github_login
        rec.installation_id = installation_id
        rec.scopes_json = scopes or []
        rec.permissions_json = permissions or {}
        if access_token is not None:
            rec.access_token_encrypted = encrypt_secret(access_token)
        if refresh_token is not None:
            rec.refresh_token_encrypted = encrypt_secret(refresh_token)
        rec.token_expires_at = token_expires_at
        rec.status = status
        rec.updated_at = now
        rec.last_validated_at = now
        rec.metadata_json = metadata or rec.metadata_json or {}
        session.flush()
        return _connection_dict(rec)


def get_connection(user_id: str, provider: str = "github_app", db_path: str | Path | None = None) -> dict[str, Any] | None:
    with db_session(db_path) as session:
        rec = session.scalar(select(GitHubConnection).where(GitHubConnection.user_id == user_id, GitHubConnection.provider == provider))
        return _connection_dict(rec) if rec else None


def list_connections(user_id: str, db_path: str | Path | None = None) -> list[dict[str, Any]]:
    with db_session(db_path) as session:
        rows = session.scalars(select(GitHubConnection).where(GitHubConnection.user_id == user_id).order_by(GitHubConnection.created_at.desc())).all()
        return [_connection_dict(r) for r in rows]


def disconnect_connection(user_id: str, provider: str = "github_app", db_path: str | Path | None = None) -> bool:
    now = _now()
    with db_session(db_path) as session:
        rec = session.scalar(select(GitHubConnection).where(GitHubConnection.user_id == user_id, GitHubConnection.provider == provider))
        if not rec:
            return False
        rec.status = "revoked"
        rec.access_token_encrypted = None
        rec.refresh_token_encrypted = None
        rec.token_expires_at = None
        rec.updated_at = now
        return True


def get_connection_token(user_id: str, provider: str = "github_app", db_path: str | Path | None = None) -> str | None:
    with db_session(db_path) as session:
        rec = session.scalar(select(GitHubConnection).where(GitHubConnection.user_id == user_id, GitHubConnection.provider == provider, GitHubConnection.status == "active"))
        if not rec or not rec.access_token_encrypted:
            return None
        if rec.token_expires_at and rec.token_expires_at.replace(tzinfo=timezone.utc) <= _now():
            return None
        return decrypt_secret(rec.access_token_encrypted)


def get_connection_token_by_id(connection_id: str, db_path: str | Path | None = None) -> str | None:
    with db_session(db_path) as session:
        rec = session.get(GitHubConnection, connection_id)
        if not rec or rec.status != "active" or not rec.access_token_encrypted:
            return None
        if rec.token_expires_at and _as_utc(rec.token_expires_at) and _as_utc(rec.token_expires_at) <= _now():
            return None
        return decrypt_secret(rec.access_token_encrypted)


def find_link_for_local_repository(repository_id: str, user_id: str, db_path: str | Path | None = None) -> dict[str, Any] | None:
    with db_session(db_path) as session:
        rec = session.scalar(
            select(GitHubRepoLink)
            .where(GitHubRepoLink.local_repository_id == repository_id, GitHubRepoLink.user_id == user_id)
            .order_by(GitHubRepoLink.updated_at.desc())
        )
        return _repo_dict(rec) if rec else None


def _connection_dict(r: GitHubConnection) -> dict[str, Any]:
    return {
        "id": r.id, "user_id": r.user_id, "provider": r.provider,
        "github_user_id": r.github_user_id, "github_login": r.github_login,
        "installation_id": r.installation_id, "scopes": r.scopes_json or [], "permissions": r.permissions_json or {},
        "status": r.status, "token_expires_at": r.token_expires_at.isoformat() if r.token_expires_at else None,
        "created_at": r.created_at.isoformat() if r.created_at else None, "updated_at": r.updated_at.isoformat() if r.updated_at else None,
        "last_validated_at": r.last_validated_at.isoformat() if r.last_validated_at else None,
        "has_token": bool(r.access_token_encrypted),
        "metadata": r.metadata_json or {},
    }


def _apply_repo_identity(rec: GitHubRepoLink, repo: dict[str, Any]) -> tuple[bool, str | None]:
    """Update a repo link's identity fields from a GitHub repo payload.

    GitHub repo IDs are immutable across renames/transfers, so matching by
    github_repo_id keeps the link stable; full_name/owner changes are
    recorded in metadata instead of creating a duplicate link.
    Returns (changed, previous_full_name).
    """
    previous = rec.full_name or None
    parsed_owner = ""
    parsed_name = ""
    raw_full = str(repo.get("full_name") or "")
    if "/" in raw_full:
        parsed_owner, parsed_name = raw_full.split("/", 1)
    owner = (repo.get("owner") or {}).get("login") or repo.get("owner_login") or parsed_owner or rec.owner_login or ""
    name = repo.get("name") or parsed_name or rec.name or ""
    full_name = repo.get("full_name") or (f"{owner}/{name}".strip("/") if owner or name else "")
    rec.owner_login = owner
    rec.name = name
    if full_name:
        rec.full_name = full_name
    for field in ("default_branch", "html_url", "clone_url"):
        value = repo.get(field)
        if value:
            setattr(rec, field, value)
    if "private" in repo:
        rec.private = bool(repo.get("private"))
    if "archived" in repo:
        rec.archived = bool(repo.get("archived"))
    if "disabled" in repo:
        rec.disabled = bool(repo.get("disabled"))
    changed = bool(previous and full_name and full_name != previous)
    metadata = dict(rec.metadata_json or {})
    if changed:
        metadata["previous_full_name"] = previous
        metadata["rename_count"] = int(metadata.get("rename_count") or 0) + 1
        metadata["last_renamed_at"] = _now().isoformat()
    rec.metadata_json = metadata
    return changed, previous


def upsert_repo_link(connection_id: str, user_id: str, repo: dict[str, Any], db_path: str | Path | None = None) -> dict[str, Any]:
    now = _now()
    gh_id = str(repo.get("id") or repo.get("github_repo_id") or "")
    if not gh_id:
        raise ValueError("github repo id required")
    with db_session(db_path) as session:
        rec = session.scalar(select(GitHubRepoLink).where(GitHubRepoLink.connection_id == connection_id, GitHubRepoLink.github_repo_id == gh_id))
        if rec is None:
            rec = GitHubRepoLink(id=_new_id("ghr"), connection_id=connection_id, user_id=user_id, github_repo_id=gh_id, created_at=now)
            session.add(rec)
        rec.user_id = user_id
        _apply_repo_identity(rec, repo)
        rec.permissions_json = repo.get("permissions") or rec.permissions_json or {}
        rec.last_synced_at = now
        rec.sync_status = repo.get("sync_status") or "ok"
        rec.sync_error = repo.get("sync_error")
        rec.metadata_json = {**(rec.metadata_json or {}), **(repo.get("metadata") or {})}
        rec.updated_at = now
        session.flush()
        return _repo_dict(rec)


def list_repo_links(user_id: str, connection_id: str | None = None, q: str | None = None, db_path: str | Path | None = None) -> list[dict[str, Any]]:
    with db_session(db_path) as session:
        stmt = select(GitHubRepoLink).where(GitHubRepoLink.user_id == user_id)
        if connection_id:
            stmt = stmt.where(GitHubRepoLink.connection_id == connection_id)
        if q:
            like = f"%{q.lower()}%"
            stmt = stmt.where(GitHubRepoLink.full_name.ilike(like))
        rows = session.scalars(stmt.order_by(GitHubRepoLink.full_name.asc())).all()
        return [_repo_dict(r) for r in rows]


def get_repo_link(link_id: str, user_id: str, db_path: str | Path | None = None) -> dict[str, Any] | None:
    with db_session(db_path) as session:
        rec = session.get(GitHubRepoLink, link_id)
        if not rec or rec.user_id != user_id:
            return None
        return _repo_dict(rec)


def set_repo_link_selected(link_id: str, user_id: str, selected: bool, db_path: str | Path | None = None) -> dict[str, Any] | None:
    with db_session(db_path) as session:
        rec = session.get(GitHubRepoLink, link_id)
        if not rec or rec.user_id != user_id:
            return None
        rec.selected = selected
        rec.updated_at = _now()
        session.flush()
        return _repo_dict(rec)


def link_local_repository(link_id: str, user_id: str, local_repository_id: str, commit_sha: str | None = None, db_path: str | Path | None = None) -> dict[str, Any] | None:
    with db_session(db_path) as session:
        rec = session.get(GitHubRepoLink, link_id)
        if not rec or rec.user_id != user_id:
            return None
        rec.local_repository_id = local_repository_id
        if commit_sha:
            rec.last_commit_sha = commit_sha
        rec.updated_at = _now()
        session.flush()
        return _repo_dict(rec)


def _repo_dict(r: GitHubRepoLink) -> dict[str, Any]:
    return {
        "id": r.id, "connection_id": r.connection_id, "user_id": r.user_id, "local_repository_id": r.local_repository_id,
        "github_repo_id": r.github_repo_id, "owner_login": r.owner_login, "name": r.name, "full_name": r.full_name,
        "default_branch": r.default_branch, "private": bool(r.private), "archived": bool(r.archived), "disabled": bool(r.disabled),
        "html_url": r.html_url, "clone_url": r.clone_url, "permissions": r.permissions_json or {},
        "last_synced_at": r.last_synced_at.isoformat() if r.last_synced_at else None,
        "last_commit_sha": r.last_commit_sha, "sync_status": r.sync_status, "sync_error": r.sync_error,
        "selected": bool(r.selected), "metadata": r.metadata_json or {},
    }


def record_webhook_delivery(source: str, delivery_id: str, event: str, signature_valid: bool, payload: dict[str, Any], db_path: str | Path | None = None) -> dict[str, Any]:
    now = _now()
    with db_session(db_path) as session:
        existing = session.scalar(select(WebhookDelivery).where(WebhookDelivery.source == source, WebhookDelivery.delivery_id == delivery_id))
        if existing:
            return {"id": existing.id, "duplicate": True, "status": existing.status}
        rec = WebhookDelivery(id=_new_id("whd"), source=source, delivery_id=delivery_id, event=event, signature_valid=signature_valid, payload_json=payload, received_at=now, status="received", attempt_count=0, next_attempt_at=now)
        session.add(rec)
        session.flush()
        return {"id": rec.id, "duplicate": False, "status": rec.status}


def mark_webhook_delivery(delivery_db_id: str, status: str, error: str | None = None, db_path: str | Path | None = None, *, next_attempt_at: datetime | None = None, increment_attempt: bool = False) -> None:
    with db_session(db_path) as session:
        rec = session.get(WebhookDelivery, delivery_db_id)
        if not rec:
            return
        rec.status = status
        rec.error = error
        if increment_attempt:
            rec.attempt_count = (rec.attempt_count or 0) + 1
        rec.next_attempt_at = next_attempt_at
        if status in {"processed", "dead_letter", "ignored", "failed"}:
            rec.processed_at = _now()
            rec.locked_at = None
        elif status == "processing":
            rec.locked_at = _now()
        else:
            rec.locked_at = None


def claim_webhook_delivery(delivery_db_id: str, db_path: str | Path | None = None) -> bool:
    """Atomically claim a due delivery (conditional UPDATE, race-safe)."""
    now = _now()
    from sqlalchemy import update as _update

    with db_session(db_path) as session:
        result = session.execute(
            _update(WebhookDelivery)
            .where(
                WebhookDelivery.id == delivery_db_id,
                WebhookDelivery.status.in_(["received", "failed_retry"]),
                (WebhookDelivery.next_attempt_at.is_(None)) | (WebhookDelivery.next_attempt_at <= now),
            )
            .values(status="processing", locked_at=now, attempt_count=WebhookDelivery.attempt_count + 1)
        )
        return bool(result.rowcount)


def recover_stale_webhook_deliveries(stale_minutes: int = 15, max_attempts: int = 5, db_path: str | Path | None = None) -> int:
    now = _now()
    cutoff = now - timedelta(minutes=stale_minutes)
    n = 0
    with db_session(db_path) as session:
        rows = session.scalars(select(WebhookDelivery).where(WebhookDelivery.status == "processing")).all()
        for rec in rows:
            if rec.locked_at and _as_utc(rec.locked_at) and _as_utc(rec.locked_at) > cutoff:
                continue
            if (rec.attempt_count or 0) >= max_attempts:
                rec.status = "dead_letter"
                rec.error = (rec.error or "") + " stale processing; max attempts reached"
                rec.processed_at = now
            else:
                rec.status = "failed_retry"
                rec.next_attempt_at = now
                rec.error = (rec.error or "") + " stale processing recovered"
            rec.locked_at = None
            n += 1
    return n


def claim_due_webhook_deliveries(limit: int = 10, db_path: str | Path | None = None) -> list[dict[str, Any]]:
    """Claim webhook deliveries that are due for processing (received or failed_retry with no future next_attempt_at)."""
    with db_session(db_path) as session:
        rows = session.scalars(
            select(WebhookDelivery)
            .where(WebhookDelivery.status.in_(["received", "failed_retry"]))
            .order_by(WebhookDelivery.received_at.asc())
            .limit(max(1, int(limit)))
        ).all()
        claimed: list[dict[str, Any]] = []
        for rec in rows:
            next_attempt = _as_utc(rec.next_attempt_at)
            if next_attempt and next_attempt > _now():
                continue
            if not claim_webhook_delivery(rec.id, db_path=db_path):
                continue
            payload_json = rec.payload_json
            payload: dict[str, Any] = {"raw": True}
            if payload_json:
                try:
                    parsed = json.loads(payload_json)
                    if isinstance(parsed, dict):
                        payload = parsed
                except Exception:
                    payload = {"raw": True}
            claimed.append({
                "id": rec.id,
                "delivery_id": rec.delivery_id,
                "event": rec.event,
                "signature_valid": bool(rec.signature_valid),
                "payload": payload,
            })
    return claimed


def process_webhook_delivery(
    delivery_db_id: str,
    delivery_id: str,
    event: str,
    signature_valid: bool,
    payload: dict[str, Any],
    *,
    actor_user_id: str | None = None,
    db_path: str | Path | None = None,
    allow_claim: bool = True,
) -> dict[str, Any]:
    """Claim a webhook delivery, process it, and finalize its durable state.

    Returns {"status": ...} with one of: processed, failed_retry, dead_letter, not_claimed.
    When allow_claim is False the caller is responsible for having claimed the delivery.
    """
    claimed = True
    if allow_claim:
        claimed = claim_webhook_delivery(delivery_db_id, db_path=db_path)
        if not claimed:
            return {"status": "not_claimed", "delivery_id": delivery_id}
    try:
        if event == "push":
            repo = payload.get("repository") or {}
            full_name = repo.get("full_name")
            gh_repo_id = str(repo.get("id") or "")
            after = payload.get("after")
            # Match by immutable GitHub repo ID first so pushes still land
            # after a rename/transfer before the next sync; fall back to
            # full_name for payloads without a repository ID.
            with db_session(db_path) as session:
                stmt = select(GitHubRepoLink).where(GitHubRepoLink.selected == True)  # noqa: E712
                if gh_repo_id and full_name:
                    stmt = stmt.where(or_(GitHubRepoLink.github_repo_id == gh_repo_id, GitHubRepoLink.full_name == full_name))
                elif gh_repo_id:
                    stmt = stmt.where(GitHubRepoLink.github_repo_id == gh_repo_id)
                else:
                    stmt = stmt.where(GitHubRepoLink.full_name == full_name)
                target_links = [(link.id, link.user_id, link.local_repository_id) for link in session.scalars(stmt).all()]
            for link_id, link_user_id, local_repository_id in target_links:
                with db_session(db_path) as session:
                    rec_link = session.get(GitHubRepoLink, link_id)
                    if rec_link is not None:
                        _apply_repo_identity(rec_link, repo)
                        rec_link.last_commit_sha = after
                        rec_link.metadata_json = {**(rec_link.metadata_json or {}), "last_push_event": delivery_id}
                        rec_link.updated_at = _now()
                if local_repository_id:
                    scan = create_scan(local_repository_id, requested_by_user_id=link_user_id, params={"trigger": "github_push", "commit": after}, db_path=db_path)
                    record_audit_event("scan.queued", "scan", scan["id"], actor_user_id=link_user_id, detail={"repository_id": local_repository_id, "trigger": "github_push", "commit": after}, db_path=db_path)
                    try:
                        get_scan_worker().wake()
                    except Exception:
                        pass
        elif event == "workflow_run":
            from .ci_monitoring import ingest_workflow_run_event

            ingest_workflow_run_event(payload, db_path=db_path)
        elif event == "repository":
            action = str(payload.get("action") or "")
            repo = payload.get("repository") or {}
            gh_repo_id = str(repo.get("id") or "")
            if gh_repo_id:
                with db_session(db_path) as session:
                    link_ids = [link.id for link in session.scalars(select(GitHubRepoLink).where(GitHubRepoLink.github_repo_id == gh_repo_id)).all()]
                for link_id in link_ids:
                    link_user_id: str | None = None
                    previous_full_name: str | None = None
                    new_full_name = str(repo.get("full_name") or "")
                    with db_session(db_path) as session:
                        rec_link = session.get(GitHubRepoLink, link_id)
                        if rec_link is None:
                            continue
                        link_user_id = rec_link.user_id
                        _changed, previous_full_name = _apply_repo_identity(rec_link, repo)
                        new_full_name = rec_link.full_name or new_full_name
                        if action == "deleted":
                            rec_link.sync_status = "deleted"
                            rec_link.sync_error = "Repository deleted on GitHub."
                            rec_link.selected = False
                            rec_link.metadata_json = {**(rec_link.metadata_json or {}), "deleted_at": _now().isoformat()}
                        elif action in {"renamed", "transferred", "edited", "archived", "unarchived", "publicized", "privatized"}:
                            if rec_link.sync_status in {"deleted", "inaccessible"}:
                                rec_link.sync_status = "ok"
                                rec_link.sync_error = None
                        rec_link.updated_at = _now()
                    if action == "deleted":
                        record_audit_event("github.repo.deleted", "github_repo_link", link_id, actor_user_id=link_user_id, detail={"github_repo_id": gh_repo_id, "full_name": new_full_name}, db_path=db_path)
                    elif previous_full_name and new_full_name and previous_full_name != new_full_name:
                        audit_action = "github.repo.transferred" if action == "transferred" else "github.repo.renamed"
                        record_audit_event(audit_action, "github_repo_link", link_id, actor_user_id=link_user_id, detail={"github_repo_id": gh_repo_id, "previous_full_name": previous_full_name, "full_name": new_full_name}, db_path=db_path)
        mark_webhook_delivery(delivery_db_id, "processed", db_path=db_path)
        return {"status": "processed", "delivery_id": delivery_id}
    except Exception as exc:
        with db_session(db_path) as session:
            rec = session.get(WebhookDelivery, delivery_db_id)
            attempt = int((rec.attempt_count or 1)) if rec else 1
        max_attempts = 5
        if attempt >= max_attempts:
            mark_webhook_delivery(delivery_db_id, "dead_letter", str(exc)[:500], db_path=db_path)
            record_audit_event("github.webhook.process_dead_letter", "webhook", delivery_id, detail={"event": event, "attempt": attempt, "error": str(exc)[:200]})
            return {"status": "dead_letter", "delivery_id": delivery_id, "error": str(exc)[:500]}
        next_attempt = _now() + timedelta(seconds=min(3600, (2 ** min(attempt - 1, 6)) * (0.5 + (attempt % 2))))
        mark_webhook_delivery(delivery_db_id, "failed_retry", str(exc)[:500], db_path=db_path, next_attempt_at=next_attempt, increment_attempt=True)
        record_audit_event("github.webhook.process_failed", "webhook", delivery_id, detail={"event": event, "attempt": attempt, "status": "failed_retry", "error": str(exc)[:200]})
        return {"status": "failed_retry", "delivery_id": delivery_id, "error": str(exc)[:500], "next_attempt_at": next_attempt}
