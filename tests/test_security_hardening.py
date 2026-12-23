import socket

import httpx
from fastapi.testclient import TestClient

from app import app

client = TestClient(app)


def test_config_and_analyze_require_authentication():
    assert client.get("/api/config").status_code == 401
    assert client.post("/api/config/test").status_code == 401
    assert client.post("/api/config", json={"base_url": "https://api.example.ai/v1", "model": "m"}).status_code == 401
    assert client.post("/api/analyze", json={"description": "A sufficiently detailed bug report.", "code": "print(1)", "mode": "demo"}).status_code == 401


def test_oversized_request_body_rejected(monkeypatch):
    from core.config import reset_settings_cache

    monkeypatch.setenv("PATCHPILOT_MAX_REQUEST_BODY_BYTES", "2048")
    reset_settings_cache()
    try:
        response = client.post(
            "/api/auth/login",
            content=b'{"email":"' + b"a" * 4096 + b'"}',
            headers={"content-type": "application/json", "content-length": "5000"},
        )
        assert response.status_code == 413
    finally:
        monkeypatch.delenv("PATCHPILOT_MAX_REQUEST_BODY_BYTES", raising=False)
        reset_settings_cache()


def test_registration_rate_limit(monkeypatch):
    import core.rate_limit as _rl
    # Freeze the fixed window so a boundary cannot reset counters mid-test
    # (window rollover itself is covered by test_window_rollover_allows_again).
    monkeypatch.setattr(_rl.time, "time", lambda: 1_800_000_030.0)

    from core.config import reset_settings_cache
    from core.store import reset_login_rate_limits_for_tests

    monkeypatch.setenv("PATCHPILOT_REGISTER_RATE_MAX_ATTEMPTS", "2")
    reset_settings_cache()
    reset_login_rate_limits_for_tests()
    try:
        first = client.post("/api/auth/register", json={"email": "rl1@example.com", "password": "password123"})
        assert first.status_code == 201
        second = client.post("/api/auth/register", json={"email": "rl2@example.com", "password": "password123"})
        assert second.status_code == 201
        third = client.post("/api/auth/register", json={"email": "rl3@example.com", "password": "password123"})
        assert third.status_code == 429
    finally:
        reset_login_rate_limits_for_tests()
        reset_settings_cache()


def test_notification_webhook_dns_rebinding_rejected(monkeypatch):
    from core.notifications import dispatch_notification, set_maintenance_policy
    from core.store import record_notification_event

    register = client.post("/api/auth/register", json={"email": "rebind@example.com", "password": "password123"})
    assert register.status_code in (200, 201)
    headers = {"Authorization": f"Bearer {register.json()['token']}"}
    import tempfile
    from pathlib import Path

    repo_dir = Path(tempfile.mkdtemp(prefix="pp-rebind-"))
    (repo_dir / "requirements.txt").write_text("requests==2.31.0\n", encoding="utf-8")
    repo = client.post("/api/repositories", json={"name": "r", "path": str(repo_dir)}, headers=headers).json()

    rebinding_url = "https://rebind.example.com/hook"
    set_maintenance_policy(repo["id"], notify_min_severity="INFO", webhook_enabled=True, webhook_url=rebinding_url)
    created = record_notification_event(repo["id"], "scan.completed", severity="HIGH", title="t", body="b")
    assert created is not None and created["status"] == "PENDING"

    def fake_getaddrinfo(host, port, *args, **kwargs):
        return [(socket.AF_INET, socket.SOCK_STREAM, 6, "", ("10.0.0.5", port))]

    monkeypatch.setattr(socket, "getaddrinfo", fake_getaddrinfo)

    result = dispatch_notification(created["id"], transport=None)
    assert result["status"] == "FAILED"
    assert "private" in result["error_detail"].lower()
    assert "could not be resolved" not in result["error_detail"].lower()


def test_production_requires_encryption_key(monkeypatch):
    from core.config import reset_settings_cache

    monkeypatch.setenv("PATCHPILOT_ENV", "production")
    monkeypatch.delenv("PATCHPILOT_TOKEN_ENCRYPTION_KEY", raising=False)
    reset_settings_cache()
    try:
        import pytest

        from core.crypto import encrypt_secret

        with pytest.raises(RuntimeError, match="ENCRYPTION_KEY"):
            encrypt_secret("value")

        ready = client.get("/api/ready")
        assert ready.status_code == 503
        assert ready.json()["error"]["details"]["checks"]["encryption_key"]["status"] == "missing"
    finally:
        monkeypatch.delenv("PATCHPILOT_ENV", raising=False)
        reset_settings_cache()


def test_development_still_allows_local_key_fallback(monkeypatch):
    from core.config import reset_settings_cache

    monkeypatch.delenv("PATCHPILOT_ENV", raising=False)
    monkeypatch.delenv("PATCHPILOT_TOKEN_ENCRYPTION_KEY", raising=False)
    reset_settings_cache()
    try:
        from core.crypto import decrypt_secret, encrypt_secret

        token = encrypt_secret("dev-value")
        assert decrypt_secret(token) == "dev-value"
    finally:
        reset_settings_cache()
