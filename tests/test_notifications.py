import json

import httpx
from fastapi.testclient import TestClient

from app import app


def _auth(client, email="notify@example.com", password="password123"):
    r = client.post("/api/auth/register", json={"email": email, "password": password})
    if r.status_code == 400 and "already registered" in r.text.lower():
        r = client.post("/api/auth/login", json={"email": email, "password": password})
    data = r.json()
    return {"Authorization": f"Bearer {data['token']}"}, data["user"]


def _make_repo(c, headers, tmp_path):
    repo_dir = tmp_path / "repo"
    repo_dir.mkdir()
    (repo_dir / "requirements.txt").write_text("requests==2.31.0\n", encoding="utf-8")
    r = c.post("/api/repositories", json={"name": "r", "path": str(repo_dir)}, headers=headers)
    return r.json()["id"]


def test_policy_set_get_masks_webhook_url(tmp_path):
    c = TestClient(app)
    headers, _ = _auth(c)
    repo_id = _make_repo(c, headers, tmp_path)
    r = c.put(
        f"/api/repositories/{repo_id}/maintenance-policy",
        json={"notify_min_severity": "HIGH", "webhook_enabled": True, "webhook_url": "https://hooks.example.com/secret-path-token"},
        headers=headers,
    )
    assert r.status_code == 200, r.text
    assert r.json()["has_webhook_url"] is True
    assert "secret-path-token" not in r.text
    assert "hooks.example.com" in r.text
    r = c.get(f"/api/repositories/{repo_id}/maintenance-policy", headers=headers)
    assert r.json()["notify_min_severity"] == "HIGH"
    assert "secret-path-token" not in r.text


def test_policy_rejects_private_ip_and_bad_severity(tmp_path):
    c = TestClient(app)
    headers, _ = _auth(c)
    repo_id = _make_repo(c, headers, tmp_path)
    r = c.put(
        f"/api/repositories/{repo_id}/maintenance-policy",
        json={"notify_min_severity": "HIGH", "webhook_enabled": True, "webhook_url": "https://10.0.0.5/hook"},
        headers=headers,
    )
    assert r.status_code == 400
    r = c.put(
        f"/api/repositories/{repo_id}/maintenance-policy",
        json={"notify_min_severity": "SEVERE", "webhook_enabled": False},
        headers=headers,
    )
    assert r.status_code == 400


def test_scan_completion_creates_notification_only_with_policy(tmp_path):
    c = TestClient(app)
    headers, _ = _auth(c)
    repo_id = _make_repo(c, headers, tmp_path)
    r = c.post(f"/api/repositories/{repo_id}/scans", json={"check_updates": False}, headers=headers)
    assert r.status_code == 202
    r = c.get(f"/api/repositories/{repo_id}/notifications", headers=headers)
    assert r.json()["total"] == 0

    c.put(
        f"/api/repositories/{repo_id}/maintenance-policy",
        json={"notify_min_severity": "INFO", "webhook_enabled": False},
        headers=headers,
    )
    r = c.post(f"/api/repositories/{repo_id}/scans", json={"check_updates": False}, headers=headers)
    assert r.status_code == 202
    r = c.get(f"/api/repositories/{repo_id}/notifications", headers=headers)
    assert r.json()["total"] >= 1
    assert r.json()["items"][0]["event_type"] == "scan.completed"
    assert r.json()["items"][0]["status"] == "RECORDED"


def test_threshold_filters_low_severity(tmp_path):
    from core.notifications import set_maintenance_policy
    from core.store import record_notification_event

    c = TestClient(app)
    headers, _ = _auth(c)
    repo_id = _make_repo(c, headers, tmp_path)
    set_maintenance_policy(repo_id, notify_min_severity="CRITICAL", webhook_enabled=False)
    assert record_notification_event(repo_id, "test.event", severity="INFO", title="low") is None
    created = record_notification_event(repo_id, "test.event", severity="CRITICAL", title="crit")
    assert created is not None
    assert created["status"] == "RECORDED"


def test_webhook_dispatch_sends_and_records(tmp_path):
    from core.notifications import dispatch_notification, set_maintenance_policy
    from core.store import record_notification_event

    c = TestClient(app)
    headers, _ = _auth(c)
    repo_id = _make_repo(c, headers, tmp_path)
    set_maintenance_policy(
        repo_id, notify_min_severity="INFO", webhook_enabled=True,
        webhook_url="https://hooks.example.com/services/secret",
    )
    created = record_notification_event(repo_id, "scan.completed", severity="HIGH", title="done", body="body", payload={"scan_id": "s1"})
    assert created["status"] == "PENDING"

    captured = {}

    def handler(request):
        captured["body"] = json.loads(request.content.decode())
        captured["path"] = request.url.path
        return httpx.Response(200, json={"ok": True})

    result = dispatch_notification(created["id"], transport=httpx.MockTransport(handler))
    assert result["status"] == "SENT"
    assert result["delivered_at"]
    assert captured["path"] == "/services/secret"
    assert captured["body"]["event_type"] == "scan.completed"
    assert captured["body"]["payload"]["scan_id"] == "s1"


def test_webhook_dispatch_failure_is_recorded(tmp_path):
    from core.notifications import dispatch_notification, set_maintenance_policy
    from core.store import record_notification_event

    c = TestClient(app)
    headers, _ = _auth(c)
    repo_id = _make_repo(c, headers, tmp_path)
    set_maintenance_policy(
        repo_id, notify_min_severity="INFO", webhook_enabled=True,
        webhook_url="https://hooks.example.com/fail",
    )
    created = record_notification_event(repo_id, "scan.completed", severity="HIGH", title="done")

    def handler(request):
        return httpx.Response(500, text="boom")

    result = dispatch_notification(created["id"], transport=httpx.MockTransport(handler))
    assert result["status"] == "FAILED"
    assert "500" in result["error_detail"]


def test_notification_dispatch_recorded_only_via_api(tmp_path):
    c = TestClient(app)
    headers, _ = _auth(c)
    repo_id = _make_repo(c, headers, tmp_path)
    c.put(f"/api/repositories/{repo_id}/maintenance-policy", json={"notify_min_severity": "INFO", "webhook_enabled": False}, headers=headers)
    c.post(f"/api/repositories/{repo_id}/scans", json={"check_updates": False}, headers=headers)
    items = c.get(f"/api/repositories/{repo_id}/notifications", headers=headers).json()["items"]
    assert items
    r = c.post(f"/api/repositories/{repo_id}/notifications/{items[0]['id']}/dispatch", headers=headers)
    assert r.status_code == 200, r.text
    assert r.json()["status"] == "RECORDED"
