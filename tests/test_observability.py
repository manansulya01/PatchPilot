from fastapi.testclient import TestClient

from app import app

client = TestClient(app)


def test_ready_reports_database_and_migrations():
    r = client.get("/api/ready")
    assert r.status_code == 200, r.text
    data = r.json()
    assert data["status"] == "ready"
    assert data["checks"]["database"]["status"] == "ok"
    assert data["checks"]["migrations"]["status"] == "ok"
    assert data["checks"]["migrations"]["current"] == data["checks"]["migrations"]["head"]


def test_metrics_requires_auth_and_is_owner_scoped(tmp_path):
    r = client.get("/api/metrics")
    assert r.status_code == 401

    reg = client.post("/api/auth/register", json={"email": "metrics@example.com", "password": "password123"})
    data = reg.json()
    headers = {"Authorization": f"Bearer {data['token']}"}
    repo_dir = tmp_path / "repo"
    repo_dir.mkdir()
    (repo_dir / "requirements.txt").write_text("requests==2.31.0\n", encoding="utf-8")
    client.post("/api/repositories", json={"name": "r", "path": str(repo_dir)}, headers=headers)

    r = client.get("/api/metrics", headers=headers)
    assert r.status_code == 200, r.text
    assert "patchpilot_repositories 1" in r.text
    assert "patchpilot_open_findings" in r.text
    assert "patchpilot_notifications_pending" in r.text
    assert "text/plain" in r.headers.get("content-type", "")


def test_hsts_only_on_https(tmp_path):
    r = client.get("/api/health")
    assert "strict-transport-security" not in r.headers
    r = client.get("/api/health", headers={"X-Forwarded-Proto": "https"})
    assert r.headers.get("strict-transport-security", "").startswith("max-age=31536000")
    # Existing security headers still present
    assert r.headers.get("x-content-type-options") == "nosniff"
    assert r.headers.get("x-request-id")


def test_docker_command_container_user(tmp_path):
    from core.verification import _docker_command

    cmd = _docker_command("patchpilot-verify-x", tmp_path, ["python", "-m", "pytest", "-q"], "python:3.12-slim", user="65534:65534")
    assert "--user" in cmd
    assert cmd[cmd.index("--user") + 1] == "65534:65534"
    cmd_default = _docker_command("patchpilot-verify-x", tmp_path, ["python"], "python:3.12-slim")
    assert "--user" not in cmd_default
