from types import SimpleNamespace

from fastapi.testclient import TestClient

from app import app, _config, _config_lock

client = TestClient(app)


def setup_function():
    with _config_lock:
        _config["api_key"] = ""
        _config["model"] = ""
        _config["base_url"] = "https://api.example.ai/v1"


def _auth(client, email="inv@example.com", password="password123"):
    r = client.post("/api/auth/register", json={"email": email, "password": password})
    if r.status_code == 400 and "already registered" in r.text.lower():
        r = client.post("/api/auth/login", json={"email": email, "password": password})
    data = r.json()
    return {"Authorization": f"Bearer {data['token']}"}, data["user"]


def _create_repo_with_finding(c, headers, tmp_path):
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
    return repo_id, key, r.json()["id"]


def test_investigation_created_for_finding(tmp_path):
    c = TestClient(app)
    headers, _ = _auth(c)
    repo_id, key, _ = _create_repo_with_finding(c, headers, tmp_path)
    r = c.get(f"/api/repositories/{repo_id}/investigations?finding_key={key}", headers=headers)
    assert r.status_code == 200
    assert r.json()["total"] >= 1
    r = c.get(f"/api/repositories/{repo_id}/investigations/compare?finding_key={key}", headers=headers)
    assert r.status_code == 200
    assert "current" in r.json()
    assert "has_comparison" in r.json()


def test_investigation_ai_explanation_disabled_without_live_inference(monkeypatch, tmp_path):
    monkeypatch.setenv("PATCHPILOT_ALLOW_LIVE_INFERENCE", "false")
    c = TestClient(app)
    headers, _ = _auth(c)
    repo_id, key, inv_id = _create_repo_with_finding(c, headers, tmp_path)
    response = c.post(f"/api/repositories/{repo_id}/investigations/{inv_id}/explanation", headers=headers)
    assert response.status_code == 403


def test_investigation_ai_explanation_returns_evidence_grounded_explanation(monkeypatch, tmp_path):
    with _config_lock:
        _config["api_key"] = "test-secret"
        _config["model"] = "example-model"
        _config["base_url"] = "https://api.example.ai/v1"

    class FakeOpenAI:
        def __init__(self, **kwargs):
            self.chat = SimpleNamespace(completions=SimpleNamespace(create=self.create))

        def create(self, **kwargs):
            return SimpleNamespace(
                model=kwargs["model"],
                choices=[SimpleNamespace(message=SimpleNamespace(content='{"explanation": "The recorded facts indicate a version mismatch."}'))],
            )

    monkeypatch.setattr("app.OpenAI", FakeOpenAI)
    c = TestClient(app)
    headers, _ = _auth(c)
    repo_id, key, inv_id = _create_repo_with_finding(c, headers, tmp_path)
    response = c.post(f"/api/repositories/{repo_id}/investigations/{inv_id}/explanation", headers=headers)
    assert response.status_code == 200
    data = response.json()
    assert data["mode"] == "live"
    assert data["investigation_id"] == inv_id
    assert data["explanation"] == "The recorded facts indicate a version mismatch."
    assert data["grounding"]["facts_count"] >= 1
    assert data["verification"]["label"] == "NOT RUN"


def test_investigation_ai_explanation_not_found(tmp_path):
    c = TestClient(app)
    headers, _ = _auth(c)
    repo_id, key, _ = _create_repo_with_finding(c, headers, tmp_path)
    response = c.post(f"/api/repositories/{repo_id}/investigations/inv-not-found/explanation", headers=headers)
    assert response.status_code == 404
