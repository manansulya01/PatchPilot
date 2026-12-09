import json

from fastapi.testclient import TestClient

from app import app


client = TestClient(app)


def _auth_headers(email="user@example.com", password="password123"):
    r = client.post("/api/auth/register", json={"email": email, "password": password})
    if r.status_code == 400 and "already registered" in r.text.lower():
        r = client.post("/api/auth/login", json={"email": email, "password": password})
    assert r.status_code in (200, 201), r.text
    token = r.json()["token"]
    return {"Authorization": f"Bearer {token}"}


def _make_repo(tmp_path):
    tmp_path.mkdir(parents=True, exist_ok=True)
    (tmp_path / "requirements.txt").write_text("requests==2.31.0\n", encoding="utf-8")
    (tmp_path / "uv.lock").write_text('[[package]]\nname="requests"\nversion="2.31.0"\n', encoding="utf-8")
    return tmp_path


def test_auth_required_for_dashboard():
    r = client.get("/api/dashboard")
    assert r.status_code == 401


def test_repository_crud_and_scan(tmp_path):
    headers = _auth_headers()
    repo_dir = _make_repo(tmp_path / "repo")
    r = client.post("/api/repositories", json={"name": "demo", "path": str(repo_dir)}, headers=headers)
    assert r.status_code == 201
    repo = r.json()
    repo_id = repo["id"]
    assert repo["name"] == "demo"

    r = client.get("/api/repositories", headers=headers)
    assert r.status_code == 200
    assert any(item["id"] == repo_id for item in r.json()["items"])

    r = client.post(f"/api/repositories/{repo_id}/scans", json={"check_updates": False}, headers=headers)
    assert r.status_code == 202
    scan_id = r.json()["scan"]["id"]

    r = client.get(f"/api/scans/{scan_id}", headers=headers)
    assert r.status_code == 200
    scan = r.json()
    assert scan["status"] == "COMPLETED"

    r = client.get(f"/api/repositories/{repo_id}/findings", headers=headers)
    assert r.status_code == 200
    assert "items" in r.json()

    r = client.get("/api/dashboard", headers=headers)
    assert r.status_code == 200
    assert r.json()["repositories"] >= 1

    r = client.delete(f"/api/repositories/{repo_id}", headers=headers)
    assert r.status_code == 200
    r = client.get(f"/api/repositories/{repo_id}", headers=headers)
    assert r.status_code == 404


def test_repository_scan_invalid_path():
    headers = _auth_headers("user2@example.com")
    r = client.post("/api/repositories", json={"name": "bad", "path": "C:/does/not/exist/hopefully"}, headers=headers)
    assert r.status_code == 400


def test_finding_detail_and_user_isolation(tmp_path):
    headers_a = _auth_headers("a@example.com")
    headers_b = _auth_headers("b@example.com")
    repo_dir = _make_repo(tmp_path / "repo2")
    (repo_dir / "package.json").write_text(json.dumps({"dependencies": {"left-pad": "1.0.0"}}), encoding="utf-8")

    r = client.post("/api/repositories", json={"name": "demo2", "path": str(repo_dir)}, headers=headers_a)
    repo_id = r.json()["id"]
    r = client.post(f"/api/repositories/{repo_id}/scans", json={"check_updates": False}, headers=headers_a)
    assert r.status_code == 202

    r = client.get(f"/api/repositories/{repo_id}/findings?limit=200", headers=headers_a)
    items = r.json()["items"]
    assert len(items) >= 1
    key = items[0]["finding_key"]
    r = client.get(f"/api/repositories/{repo_id}/findings/{key}", headers=headers_a)
    assert r.status_code == 200

    # user B cannot see user A repo
    r = client.get(f"/api/repositories/{repo_id}", headers=headers_b)
    assert r.status_code == 404
    r = client.get(f"/api/repositories/{repo_id}/findings", headers=headers_b)
    assert r.status_code == 404