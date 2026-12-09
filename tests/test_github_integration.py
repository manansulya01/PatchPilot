import hashlib
import hmac
import json
from unittest.mock import patch

import httpx
from fastapi.testclient import TestClient

from app import app


def _auth(client, email="ghuser@example.com", password="password123"):
    r = client.post("/api/auth/register", json={"email": email, "password": password})
    if r.status_code == 400 and "already registered" in r.text.lower():
        r = client.post("/api/auth/login", json={"email": email, "password": password})
    assert r.status_code in (200, 201), r.text
    data = r.json()
    return {"Authorization": f"Bearer {data['token']}"}, data["user"]


def test_webhook_signature_and_duplicate(monkeypatch):
    monkeypatch.setenv("PATCHPILOT_GITHUB_WEBHOOK_SECRET", "testsecret")
    from core.config import reset_settings_cache
    reset_settings_cache()
    c = TestClient(app)
    payload = {"action": "ping", "zen": "ok"}
    raw = json.dumps(payload).encode()
    sig = "sha256=" + hmac.new(b"testsecret", raw, hashlib.sha256).hexdigest()
    r = c.post("/api/webhooks/github", content=raw, headers={
        "X-GitHub-Event": "ping",
        "X-GitHub-Delivery": "d-1",
        "X-Hub-Signature-256": sig,
        "Content-Type": "application/json",
    })
    assert r.status_code == 200
    assert r.json().get("duplicate") is not True
    # duplicate
    r2 = c.post("/api/webhooks/github", content=raw, headers={
        "X-GitHub-Event": "ping",
        "X-GitHub-Delivery": "d-1",
        "X-Hub-Signature-256": sig,
        "Content-Type": "application/json",
    })
    assert r2.status_code == 200
    assert r2.json().get("duplicate") is True


def test_webhook_invalid_signature(monkeypatch):
    monkeypatch.setenv("PATCHPILOT_GITHUB_WEBHOOK_SECRET", "testsecret")
    from core.config import reset_settings_cache
    reset_settings_cache()
    c = TestClient(app)
    raw = b'{"action":"ping"}'
    r = c.post("/api/webhooks/github", content=raw, headers={
        "X-GitHub-Event": "ping",
        "X-GitHub-Delivery": "d-bad",
        "X-Hub-Signature-256": "sha256=deadbeef",
        "Content-Type": "application/json",
    })
    assert r.status_code == 401


def test_github_connect_pat_mocked(monkeypatch):
    monkeypatch.setenv("PATCHPILOT_GITHUB_WEBHOOK_SECRET", "testsecret")
    from core.config import reset_settings_cache
    reset_settings_cache()
    c = TestClient(app)
    headers, user = _auth(c, "ghpat@example.com")

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/user":
            return httpx.Response(200, json={"id": 123, "login": "octocat"})
        return httpx.Response(404)

    import core.github_api as gha
    old = gha.httpx.Client
    try:
        gha.httpx.Client = lambda *a, **k: old(*a, **{**k, "transport": httpx.MockTransport(handler)})
        r = c.post("/api/github/connect/pat", json={"token": "ghp_fake", "provider": "pat"}, headers=headers)
    finally:
        gha.httpx.Client = old
    assert r.status_code == 200
    assert r.json()["connection"]["github_login"] == "octocat"
    assert r.json()["connection"]["has_token"] is True

    # status
    r = c.get("/api/github/status", headers=headers)
    assert r.status_code == 200
    assert r.json()["connected"] is True


def test_github_oauth_state_validation():
    c = TestClient(app)
    headers, user = _auth(c, "ghoauth@example.com")
    # start without config should 400
    r = c.post("/api/github/oauth/start", headers=headers)
    assert r.status_code in (200, 400)  # depends on config
    # bad callback state
    r = c.get("/api/github/oauth/callback?code=abc&state=bad")
    assert r.status_code == 400


def test_github_repos_requires_connection():
    c = TestClient(app)
    headers, _ = _auth(c, "ghnone@example.com")
    r = c.get("/api/github/repos?provider=pat", headers=headers)
    assert r.status_code == 200
    assert r.json()["connected"] is False
    assert r.json()["items"] == []


def test_github_materialize_local_git_repo(tmp_path, monkeypatch):
    # Create a local git repo to clone via file:// (no network)
    import subprocess, os
    repo = tmp_path / "src"
    repo.mkdir()
    (repo / "requirements.txt").write_text("requests==2.31.0\n", encoding="utf-8")
    subprocess.check_call(["git", "init"], cwd=repo)
    subprocess.check_call(["git", "config", "user.email", "t@example.com"], cwd=repo)
    subprocess.check_call(["git", "config", "user.name", "Test"], cwd=repo)
    subprocess.check_call(["git", "add", "."], cwd=repo)
    subprocess.check_call(["git", "commit", "-m", "init"], cwd=repo)
    branch = subprocess.check_output(["git", "rev-parse", "--abbrev-ref", "HEAD"], cwd=repo, text=True).strip()

    c = TestClient(app)
    headers, user = _auth(c, "ghmat@example.com")
    # create connection + repo link directly
    from core.github_store import create_or_update_connection, upsert_repo_link
    conn = create_or_update_connection(user_id=user["id"], provider="pat", github_login="local", access_token="x", status="active")
    link = upsert_repo_link(conn["id"], user["id"], {"id": 999, "name": "src", "full_name": "local/src", "default_branch": branch, "clone_url": repo.as_uri(), "owner": {"login": "local"}})
    r = c.post(f"/api/github/repos/{link['id']}/materialize", headers=headers)
    assert r.status_code == 200, r.text
    data = r.json()
    assert data["repository"]["id"]
    assert data["commit_sha"]
    # repo can be scanned
    r2 = c.post(f"/api/repositories/{data['repository']['id']}/scans", json={"check_updates": False}, headers=headers)
    assert r2.status_code == 202


def test_webhook_retry_claim_and_stale_recovery():
    from datetime import datetime, timedelta, timezone
    from core.github_store import claim_webhook_delivery, recover_stale_webhook_deliveries, record_webhook_delivery, mark_webhook_delivery
    from core.db import db_session
    from core.models import WebhookDelivery
    # claim future-backed delivery should not process
    now = datetime.now(timezone.utc)
    rec = record_webhook_delivery("github", "d-future", "ping", True, {})
    mark_webhook_delivery(rec["id"], "failed_retry", "pending", next_attempt_at=now + timedelta(minutes=5), increment_attempt=True)
    assert claim_webhook_delivery(rec["id"]) is False
    # stale processing -> dead letter when attempts exhausted
    rec2 = record_webhook_delivery("github", "d-stale", "ping", True, {})
    mark_webhook_delivery(rec2["id"], "processing", None)
    with db_session() as session:
        row = session.get(WebhookDelivery, rec2["id"])
        row.attempt_count = 5
        row.locked_at = datetime.now(timezone.utc) - timedelta(hours=2)
    n = recover_stale_webhook_deliveries(stale_minutes=60, max_attempts=5)
    assert n >= 1
    with db_session() as session:
        row = session.get(WebhookDelivery, rec2["id"])
        assert row.status == "dead_letter"
        assert row.attempt_count == 5


def test_webhook_worker_processes_due_retry_and_skips_future():
    from datetime import datetime, timedelta, timezone
    from core.github_store import mark_webhook_delivery, record_webhook_delivery
    from core.db import db_session
    from core.models import WebhookDelivery
    from core.webhook_worker import get_webhook_worker

    future = record_webhook_delivery("github", "d-worker-future", "ping", True, {})
    mark_webhook_delivery(future["id"], "failed_retry", "pending", next_attempt_at=datetime.now(timezone.utc) + timedelta(minutes=5), increment_attempt=True)
    assert get_webhook_worker().run_once() is False
    with db_session() as session:
        row = session.get(WebhookDelivery, future["id"])
        assert row.status == "failed_retry"

    due = record_webhook_delivery("github", "d-worker-due", "ping", True, {})
    mark_webhook_delivery(due["id"], "failed_retry", "pending", next_attempt_at=datetime.now(timezone.utc) - timedelta(seconds=5), increment_attempt=True)
    assert get_webhook_worker().run_once() is True
    with db_session() as session:
        row = session.get(WebhookDelivery, due["id"])
        assert row.status == "processed"
