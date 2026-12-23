from datetime import datetime, timedelta, timezone

from fastapi.testclient import TestClient

from app import app


def _auth(client, email="maint@example.com", password="password123"):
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


def _backdate_schedule(repo_id, last_scheduled):
    from core.db import db_session
    from core.models import Repository

    with db_session() as session:
        repo = session.get(Repository, repo_id)
        repo.last_scheduled_scan_at = last_scheduled
        repo.last_scanned_at = last_scheduled


def test_scan_schedule_update_and_get(tmp_path):
    c = TestClient(app)
    headers, _ = _auth(c)
    repo_id = _make_repo(c, headers, tmp_path)
    r = c.put(f"/api/repositories/{repo_id}/scan-schedule", json={"enabled": True, "interval_hours": 12}, headers=headers)
    assert r.status_code == 200, r.text
    assert r.json()["enabled"] is True
    assert r.json()["interval_hours"] == 12
    r = c.get(f"/api/repositories/{repo_id}/scan-schedule", headers=headers)
    assert r.json()["interval_hours"] == 12
    r = c.put(f"/api/repositories/{repo_id}/scan-schedule", json={"enabled": True, "interval_hours": 0}, headers=headers)
    assert r.status_code == 422


def test_run_due_creates_scan_once_when_due(tmp_path):
    c = TestClient(app)
    headers, _ = _auth(c)
    repo_id = _make_repo(c, headers, tmp_path)
    c.put(f"/api/repositories/{repo_id}/scan-schedule", json={"enabled": True, "interval_hours": 24}, headers=headers)

    r = c.post(f"/api/repositories/{repo_id}/scan-schedule/run-due", headers=headers)
    assert r.json()["created_count"] == 0

    _backdate_schedule(repo_id, datetime.now(timezone.utc) - timedelta(hours=25))
    r = c.post(f"/api/repositories/{repo_id}/scan-schedule/run-due", headers=headers)
    assert r.status_code == 200, r.text
    assert r.json()["created_count"] == 1
    assert r.json()["created"][0]["params"].get("trigger") == "scheduled"

    r2 = c.post(f"/api/repositories/{repo_id}/scan-schedule/run-due", headers=headers)
    assert r2.json()["created_count"] == 0


def test_disabled_schedule_never_due(tmp_path):
    c = TestClient(app)
    headers, _ = _auth(c)
    repo_id = _make_repo(c, headers, tmp_path)
    c.put(f"/api/repositories/{repo_id}/scan-schedule", json={"enabled": False, "interval_hours": 1}, headers=headers)
    _backdate_schedule(repo_id, datetime.now(timezone.utc) - timedelta(days=3))
    r = c.post(f"/api/repositories/{repo_id}/scan-schedule/run-due", headers=headers)
    assert r.json()["created_count"] == 0


def test_health_trends_after_scan(tmp_path):
    c = TestClient(app)
    headers, _ = _auth(c)
    repo_id = _make_repo(c, headers, tmp_path)
    r = c.post(f"/api/repositories/{repo_id}/scans", json={"check_updates": False}, headers=headers)
    assert r.status_code == 202
    r = c.get(f"/api/repositories/{repo_id}/health-trends?limit=5", headers=headers)
    assert r.status_code == 200, r.text
    data = r.json()
    assert len(data["points"]) >= 1
    assert "CRITICAL" in data["current_open_by_severity"]
    assert data["current_open_total"] >= 0


def test_scan_schedule_owner_scope(tmp_path):
    c = TestClient(app)
    headers, _ = _auth(c)
    repo_id = _make_repo(c, headers, tmp_path)
    other_headers, _ = _auth(c, "maint-other@example.com")
    r = c.get(f"/api/repositories/{repo_id}/scan-schedule", headers=other_headers)
    assert r.status_code == 404
    r = c.get(f"/api/repositories/{repo_id}/health-trends", headers=other_headers)
    assert r.status_code == 404
