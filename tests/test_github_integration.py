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
