from __future__ import annotations

from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

from sqlalchemy import select

from .ai_providers import classify_provider, provider_info
from .crypto import decrypt_secret, encrypt_secret
from .db import db_session
from .models import AIConnection
from .store import _dt, _new_id, _now


def validate_base_url(base_url: str) -> str:
    cleaned = (base_url or "").strip().rstrip("/")
    parsed = urlsplit(cleaned)
    host = (parsed.hostname or "").lower()
    is_secure_remote = parsed.scheme == "https" and bool(host)
    is_local_loopback = parsed.scheme == "http" and host in {"127.0.0.1", "localhost", "::1"}
    if parsed.username or parsed.password or not (is_secure_remote or is_local_loopback):
        raise ValueError("Use an HTTPS API endpoint; HTTP is allowed only for localhost loopback development.")
    return cleaned


def _masked(rec: AIConnection) -> dict[str, Any]:
    return {
        "id": rec.id,
        "provider": rec.provider,
        "label": rec.label or rec.provider,
        "base_url": rec.base_url,
        "model": rec.model,
        "key_present": bool(rec.api_key_encrypted),
        "is_default": bool(rec.is_default),
        "status": rec.status,
        "last_tested_at": _dt(rec.last_tested_at),
        "last_test_status": rec.last_test_status,
        "created_at": _dt(rec.created_at),
        "updated_at": _dt(rec.updated_at),
        "provider_info": provider_info(rec.base_url, key_present=bool(rec.api_key_encrypted)),
    }


def list_ai_connections(user_id: str, db_path: str | Path | None = None) -> list[dict[str, Any]]:
    with db_session(db_path) as session:
        rows = session.scalars(
            select(AIConnection)
            .where(AIConnection.user_id == user_id)
            .order_by(AIConnection.is_default.desc(), AIConnection.updated_at.desc())
        ).all()
        return [_masked(r) for r in rows]


def get_default_connection(user_id: str, db_path: str | Path | None = None) -> AIConnection | None:
    with db_session(db_path) as session:
        return session.scalar(
            select(AIConnection)
            .where(AIConnection.user_id == user_id, AIConnection.status == "active")
            .order_by(AIConnection.is_default.desc(), AIConnection.updated_at.desc())
        )


def resolve_user_ai_config(user_id: str, server_default: dict[str, Any] | None = None, db_path: str | Path | None = None) -> dict[str, Any]:
    """Resolve the effective AI config for exactly one user.

    Precedence: the user's own saved connection, then the deployment-level
    server default (env-seeded). Another user's runtime configuration is
    never consulted.
    """
    rec = get_default_connection(user_id, db_path=db_path)
    if rec is not None:
        try:
            api_key = decrypt_secret(rec.api_key_encrypted) or ""
        except ValueError:
            api_key = ""
        return {
            "configured": bool(rec.base_url and rec.model),
            "base_url": rec.base_url,
            "model": rec.model,
            "api_key": api_key,
            "key_present": bool(rec.api_key_encrypted),
            "source": "user_connection",
            "connection_id": rec.id,
            "provider": classify_provider(rec.base_url),
        }
    default = server_default or {"base_url": "", "model": "", "api_key": ""}
    base_url = str(default.get("base_url") or "")
    model = str(default.get("model") or "")
    return {
        "configured": bool(base_url and model),
        "base_url": base_url,
        "model": model,
        "api_key": str(default.get("api_key") or ""),
        "key_present": bool(default.get("api_key")),
        "source": "server_default" if (base_url or model) else "none",
        "connection_id": None,
        "provider": classify_provider(base_url),
    }


def save_user_ai_connection(
    user_id: str,
    *,
    base_url: str,
    model: str,
    api_key: str | None = None,
    label: str | None = None,
    db_path: str | Path | None = None,
) -> dict[str, Any]:
    cleaned_url = validate_base_url(base_url)
    cleaned_model = (model or "").strip()
    if not cleaned_model:
        raise ValueError("Enter the model ID exposed by your provider.")
    provider = classify_provider(cleaned_url)
    now = _now()
    with db_session(db_path) as session:
        rec = session.scalar(
            select(AIConnection)
            .where(AIConnection.user_id == user_id)
            .order_by(AIConnection.is_default.desc(), AIConnection.updated_at.desc())
        )
        if rec is None:
            rec = AIConnection(id=_new_id("aic"), user_id=user_id, is_default=True, created_at=now, metadata_json={})
            session.add(rec)
        rec.provider = provider
        rec.label = (label or provider)[:120]
        rec.base_url = cleaned_url
        rec.model = cleaned_model
        if api_key:
            rec.api_key_encrypted = encrypt_secret(api_key.strip())
        rec.is_default = True
        rec.status = "active"
        rec.updated_at = now
        session.flush()
        return _masked(rec)


def clear_user_ai_connections(user_id: str, db_path: str | Path | None = None) -> int:
    with db_session(db_path) as session:
        rows = session.scalars(select(AIConnection).where(AIConnection.user_id == user_id)).all()
        for row in rows:
            session.delete(row)
        return len(rows)


def delete_user_ai_connection(user_id: str, connection_id: str, db_path: str | Path | None = None) -> bool:
    with db_session(db_path) as session:
        rec = session.get(AIConnection, connection_id)
        if not rec or rec.user_id != user_id:
            return False
        session.delete(rec)
        return True


def mark_connection_tested(user_id: str, connection_id: str | None, status: str, db_path: str | Path | None = None) -> None:
    if not connection_id:
        return
    with db_session(db_path) as session:
        rec = session.get(AIConnection, connection_id)
        if rec and rec.user_id == user_id:
            rec.last_tested_at = _now()
            rec.last_test_status = status
