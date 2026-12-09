from fastapi.testclient import TestClient
from app import app

def _auth(client, email="inv@example.com", password="password123"):
    r = client.post("/api/auth/register", json={"email": email, "password": password})
    if r.status_code == 400 and "already registered" in r.text.lower():
        r = client.post("/api/auth/login", json={"email": email, "password": password})
    data = r.json()
    return {"Authorization": f"Bearer {data['token']}"}, data["user"]


def test_investigation_created_for_finding(tmp_path):
    c = TestClient(app)
    headers, _ = _auth(c)
    repo_dir = tmp_path / "repo"
    repo_dir.mkdir()
    (repo_dir / "requirements.txt").write_text("requests==2.31.0\n", encoding="utf-8")
    r = c.post("/api/repositories", json={"name": "r", "path": str(repo_dir)}, headers=headers)
    repo_id = r.json()["id"]
    r = c.post(f"/api/repositories/{repo_id}/scans", json={"check_updates": False}, headers=headers)
    assert r.status_code == 202
    findings = c.get(f"/api/repositories/{repo_id}/findings?limit=200", headers=headers).json()["items"]
    assert findings
    key = findings[0]["finding_key"]
    r = c.post(f"/api/repositories/{repo_id}/findings/{key}/investigations", headers=headers)
    assert r.status_code == 201
    inv = r.json()
    assert inv["finding_key"] == key
    assert inv["facts"]
    assert inv["schema_version"] == "1.0"
    r = c.get(f"/api/repositories/{repo_id}/investigations?finding_key={key}", headers=headers)
    assert r.status_code == 200
    assert r.json()["total"] >= 1
    r = c.get(f"/api/repositories/{repo_id}/investigations/compare?finding_key={key}", headers=headers)
    assert r.status_code == 200
    assert "current" in r.json()
    assert "has_comparison" in r.json()
