import json

from fastapi.testclient import TestClient

from app import app


client = TestClient(app)


def _make_repo(tmp_path):
    tmp_path.mkdir(parents=True, exist_ok=True)
    (tmp_path / "requirements.txt").write_text("requests==2.31.0\n", encoding="utf-8")
    (tmp_path / "uv.lock").write_text('[[package]]\nname="requests"\nversion="2.31.0"\n', encoding="utf-8")
    return tmp_path


def test_dashboard_empty():
    r = client.get("/api/dashboard")
    assert r.status_code == 200
    data = r.json()
    assert data["repositories"] == 0
    assert data["open_findings"] == 0
    assert "open_by_severity" in data


def test_repository_crud_and_scan(tmp_path):
    repo_dir = _make_repo(tmp_path / "repo")
    # create
    r = client.post("/api/repositories", json={"name": "demo", "path": str(repo_dir)})
    assert r.status_code == 201
    repo = r.json()
    repo_id = repo["id"]
    assert repo["name"] == "demo"

    # list
    r = client.get("/api/repositories")
    assert r.status_code == 200
    assert any(item["id"] == repo_id for item in r.json()["items"])

    # scan (background task runs synchronously in TestClient)
    r = client.post(f"/api/repositories/{repo_id}/scans", json={"check_updates": False})
    assert r.status_code == 202
    scan_id = r.json()["scan"]["id"]

    r = client.get(f"/api/scans/{scan_id}")
    assert r.status_code == 200
    scan = r.json()
    assert scan["status"] in {"COMPLETED", "FAILED"}
    assert scan["status"] == "COMPLETED"

    # findings
    r = client.get(f"/api/repositories/{repo_id}/findings")
    assert r.status_code == 200
    findings = r.json()
    assert "items" in findings
    assert findings["total"] >= 0

    # dashboard reflects data
    r = client.get("/api/dashboard")
    assert r.status_code == 200
    assert r.json()["repositories"] >= 1

    # delete
    r = client.delete(f"/api/repositories/{repo_id}")
    assert r.status_code == 200
    r = client.get(f"/api/repositories/{repo_id}")
    assert r.status_code == 404


def test_repository_scan_invalid_path():
    r = client.post("/api/repositories", json={"name": "bad", "path": "C:/does/not/exist/hopefully"})
    assert r.status_code == 400


def test_finding_detail_endpoint(tmp_path):
    repo_dir = _make_repo(tmp_path / "repo2")
    (repo_dir / "package.json").write_text(json.dumps({"dependencies": {"left-pad": "1.0.0"}}), encoding="utf-8")
    # no lockfile -> should create missing lockfile finding
    r = client.post("/api/repositories", json={"name": "demo2", "path": str(repo_dir)})
    repo_id = r.json()["id"]
    r = client.post(f"/api/repositories/{repo_id}/scans", json={"check_updates": False})
    assert r.status_code == 202
    r = client.get(f"/api/repositories/{repo_id}/findings?limit=200")
    items = r.json()["items"]
    assert len(items) >= 1
    key = items[0]["finding_key"]
    r = client.get(f"/api/repositories/{repo_id}/findings/{key}")
    assert r.status_code == 200
    detail = r.json()
    assert detail["finding_key"] == key
    assert "evidence" in detail