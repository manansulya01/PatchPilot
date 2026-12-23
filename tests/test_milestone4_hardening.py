import os
import sqlite3
import subprocess
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app import app


def _client():
    return TestClient(app)


def _auth(client, email="user@example.com", password="password123"):
    r = client.post("/api/auth/register", json={"email": email, "password": password})
    if r.status_code == 400 and "already registered" in r.text.lower():
        r = client.post("/api/auth/login", json={"email": email, "password": password})
    assert r.status_code in (200, 201), r.text
    data = r.json()
    return {"Authorization": f"Bearer {data['token']}"}, data["user"]


def _make_repo(tmp_path):
    tmp_path.mkdir(parents=True, exist_ok=True)
    (tmp_path / "requirements.txt").write_text("requests==2.31.0\n", encoding="utf-8")
    return tmp_path


def test_error_schema_validation():
    c = _client()
    r = c.post("/api/auth/register", json={"email": "bad"})
    assert r.status_code == 422
    body = r.json()
    assert "error" in body
    assert body["error"]["code"] == "validation_error"
    assert body["error"]["message"]
    assert isinstance(body["error"]["details"], list)
    assert "detail" in body  # backward compat


def test_error_schema_unauthorized():
    c = _client()
    r = c.get("/api/dashboard")
    assert r.status_code == 401
    body = r.json()
    assert body["error"]["code"] == "unauthorized"


def test_session_expiry_and_revocation(tmp_path, monkeypatch):
    c = _client()
    headers, user = _auth(c, "expire@example.com")
    # Create a session with short TTL directly
    from core.store import create_auth_session, get_user_by_token
    tok = create_auth_session(user["id"], ttl_hours=1)
    assert get_user_by_token(tok["token"]) is not None

    # Expire by manipulating DB
    from core.db import db_session
    from core.models import AuthSession
    with db_session() as s:
        rec = s.query(AuthSession).filter_by(user_id=user["id"]).all()[-1]
        rec.expires_at = datetime.now(timezone.utc) - timedelta(seconds=1)
    assert get_user_by_token(tok["token"]) is None

    # Revocation
    tok2 = create_auth_session(user["id"], ttl_hours=1)
    r = c.post("/api/auth/logout", headers={"Authorization": f"Bearer {tok2['token']}"})
    assert r.status_code == 200
    assert get_user_by_token(tok2["token"]) is None


def test_logout_all_revokes_sessions():
    c = _client()
    headers, user = _auth(c, "logoutall@example.com")
    from core.store import create_auth_session, get_user_by_token
    t1 = create_auth_session(user["id"])
    t2 = create_auth_session(user["id"])
    assert get_user_by_token(t1["token"]) is not None
    r = c.post("/api/auth/logout-all", headers=headers)
    assert r.status_code == 200
    assert r.json()["revoked_sessions"] >= 1
    assert get_user_by_token(t1["token"]) is None
    assert get_user_by_token(t2["token"]) is None


def test_login_rate_limit(monkeypatch):
    import core.rate_limit as _rl
    # Freeze the fixed window so a boundary cannot reset counters mid-test
    # (window rollover itself is covered by test_window_rollover_allows_again).
    monkeypatch.setattr(_rl.time, "time", lambda: 1_800_000_030.0)

    monkeypatch.setenv("PATCHPILOT_LOGIN_RATE_MAX_ATTEMPTS", "3")
    monkeypatch.setenv("PATCHPILOT_LOGIN_RATE_WINDOW_SECONDS", "300")
    from core.config import reset_settings_cache
    from core.store import reset_login_rate_limits_for_tests
    reset_settings_cache()
    reset_login_rate_limits_for_tests()
    c = _client()
    c.post("/api/auth/register", json={"email": "rl@example.com", "password": "password123"})
    for _ in range(3):
        r = c.post("/api/auth/login", json={"email": "rl@example.com", "password": "wrongpass"})
        assert r.status_code == 401
    r = c.post("/api/auth/login", json={"email": "rl@example.com", "password": "wrongpass"})
    assert r.status_code == 429
    assert r.json()["error"]["code"] == "rate_limited"


def test_secure_bootstrap_requires_configured_admin(monkeypatch):
    monkeypatch.setenv("PATCHPILOT_BOOTSTRAP_ADMIN_EMAIL", "admin@corp.test")
    monkeypatch.setenv("PATCHPILOT_BOOTSTRAP_ADMIN_PASSWORD", "supersecret123")
    from core.config import reset_settings_cache
    reset_settings_cache()
    c = _client()
    r = c.post("/api/auth/register", json={"email": "user@example.com", "password": "password123"})
    assert r.status_code == 403
    r = c.post("/api/auth/register", json={"email": "admin@corp.test", "password": "wrongpassword1"})
    assert r.status_code == 403
    r = c.post("/api/auth/register", json={"email": "admin@corp.test", "password": "supersecret123"})
    assert r.status_code == 201
    assert r.json()["user"]["role"] == "admin"


def test_registration_can_be_disabled(monkeypatch):
    monkeypatch.setenv("PATCHPILOT_ALLOW_REGISTRATION", "false")
    from core.config import reset_settings_cache
    reset_settings_cache()
    c = _client()
    # first user bootstrap still allowed
    r = c.post("/api/auth/register", json={"email": "first@example.com", "password": "password123"})
    assert r.status_code == 201
    r = c.post("/api/auth/register", json={"email": "second@example.com", "password": "password123"})
    assert r.status_code == 403


def test_cross_user_isolation(tmp_path):
    c = _client()
    h1, _ = _auth(c, "iso1@example.com")
    h2, _ = _auth(c, "iso2@example.com")
    repo_dir = _make_repo(tmp_path / "iso-repo")
    r = c.post("/api/repositories", json={"name": "r1", "path": str(repo_dir)}, headers=h1)
    assert r.status_code == 201
    repo_id = r.json()["id"]
    r = c.post(f"/api/repositories/{repo_id}/scans", json={"check_updates": False}, headers=h1)
    assert r.status_code == 202
    # user2 cannot access
    assert c.get(f"/api/repositories/{repo_id}", headers=h2).status_code == 404
    assert c.get(f"/api/repositories/{repo_id}/scans", headers=h2).status_code == 404
    assert c.get(f"/api/repositories/{repo_id}/findings", headers=h2).status_code == 404
    assert c.delete(f"/api/repositories/{repo_id}", headers=h2).status_code == 404
    # scan id isolation
    scans = c.get(f"/api/repositories/{repo_id}/scans", headers=h1).json()["items"]
    scan_id = scans[0]["id"]
    assert c.get(f"/api/scans/{scan_id}", headers=h2).status_code == 404


def test_audit_events_and_access_control(tmp_path):
    c = _client()
    h1, u1 = _auth(c, "aud1@example.com")
    h2, u2 = _auth(c, "aud2@example.com")
    repo_dir = _make_repo(tmp_path / "aud-repo")
    r = c.post("/api/repositories", json={"name": "aud", "path": str(repo_dir)}, headers=h1)
    repo_id = r.json()["id"]
    c.post(f"/api/repositories/{repo_id}/scans", json={"check_updates": False}, headers=h1)

    r = c.get("/api/audit", headers=h1)
    assert r.status_code == 200
    actions = [i["action"] for i in r.json()["items"]]
    assert "auth.register" in actions or "auth.login" in actions
    assert any(a.startswith("scan.") or a.startswith("repository.") or a.startswith("auth.") for a in actions)

    # user2 should not see user1's audit events
    r2 = c.get("/api/audit", headers=h2)
    assert r2.status_code == 200
    for item in r2.json()["items"]:
        assert item["actor_user_id"] == u2["id"]


def test_audit_retention_prune(monkeypatch):
    monkeypatch.setenv("PATCHPILOT_AUDIT_RETENTION_DAYS", "1")
    from core.config import reset_settings_cache
    from core.store import prune_audit_events, record_audit_event, list_audit_events
    from core.db import db_session
    from core.models import AuditEvent
    reset_settings_cache()
    record_audit_event("test.old", "test", detail={"x": 1})
    # Make it old
    with db_session() as s:
        evt = s.query(AuditEvent).filter_by(action="test.old").first()
        evt.created_at = datetime.now(timezone.utc) - timedelta(days=5)
    deleted = prune_audit_events()
    assert deleted >= 1
    remaining = list_audit_events(action="test.old")
    assert remaining["total"] == 0


def test_scan_worker_restart_recovery(tmp_path):
    # Simulate interrupted RUNNING scan, then startup recovery
    c = _client()
    headers, user = _auth(c, "rec@example.com")
    repo_dir = _make_repo(tmp_path / "rec-repo")
    r = c.post("/api/repositories", json={"name": "rec", "path": str(repo_dir)}, headers=headers)
    repo_id = r.json()["id"]
    # Create scan and mark running as if interrupted
    from core.store import create_scan
    scan = create_scan(repo_id, requested_by_user_id=user["id"])
    from core.db import db_session
    from core.models import Scan
    with db_session() as s:
        row = s.get(Scan, scan["id"])
        row.status = "RUNNING"
        row.claimed_at = datetime.now(timezone.utc) - timedelta(hours=1)
        row.heartbeat_at = datetime.now(timezone.utc) - timedelta(hours=1)
        row.attempt_count = 1
        row.max_attempts = 2
    from core.store import requeue_interrupted_scans_on_startup, get_scan
    n = requeue_interrupted_scans_on_startup()
    assert n >= 1
    after = get_scan(scan["id"])
    assert after["status"] in {"QUEUED", "FAILED"}  # requeued for retry


def test_stale_scan_recovery():
    c = _client()
    headers, user = _auth(c, "stale@example.com")
    from core.store import create_scan, recover_stale_scans, get_scan
    # need a repo
    from core.store import create_repository
    repo = create_repository("r", str(Path.cwd()), owner_id=user["id"])
    scan = create_scan(repo["id"], requested_by_user_id=user["id"])
    from core.db import db_session
    from core.models import Scan
    with db_session() as s:
        row = s.get(Scan, scan["id"])
        row.status = "RUNNING"
        row.heartbeat_at = datetime.now(timezone.utc) - timedelta(minutes=60)
        row.attempt_count = 2
        row.max_attempts = 2
    recovered = recover_stale_scans(stale_minutes=30)
    assert recovered >= 1
    after = get_scan(scan["id"])
    assert after["status"] == "FAILED"
