from fastapi.testclient import TestClient

from app import app, _config, _config_lock

client = TestClient(app)


def _reset_server_default():
    with _config_lock:
        _config["api_key"] = ""
        _config["model"] = ""
        _config["base_url"] = ""


def _auth(email, password="password123"):
    r = client.post("/api/auth/register", json={"email": email, "password": password})
    if r.status_code == 400 and "already registered" in r.text.lower():
        r = client.post("/api/auth/login", json={"email": email, "password": password})
    data = r.json()
    return {"Authorization": f"Bearer {data['token']}"}, data["user"]


def test_user_ai_config_is_tenant_isolated():
    _reset_server_default()
    alice, alice_user = _auth("ai-alice@example.com")
    bob, bob_user = _auth("ai-bob@example.com")

    r = client.post("/api/config", json={"base_url": "https://alice.example.ai/v1", "model": "alice-model", "api_key": "alice-secret"}, headers=alice)
    assert r.status_code == 200, r.text
    assert "alice-secret" not in r.text
    assert r.json()["base_url"] == "https://alice.example.ai/v1"
    assert r.json()["source"] == "user_connection"

    # Bob must never see or inherit Alice's connection.
    bob_cfg = client.get("/api/config", headers=bob).json()
    assert bob_cfg["base_url"] == ""
    assert bob_cfg["model"] == ""
    assert bob_cfg["configured"] is False
    assert bob_cfg["source"] == "none"
    assert "alice" not in str(bob_cfg).lower()

    bob_analyze = client.post("/api/analyze", json={"description": "A sufficiently detailed bug report.", "code": "print(1)", "mode": "live"}, headers=bob)
    assert bob_analyze.status_code == 503

    # Bob saves his own config; Alice's stays intact.
    r = client.post("/api/config", json={"base_url": "https://bob.example.ai/v1", "model": "bob-model"}, headers=bob)
    assert r.status_code == 200
    alice_cfg = client.get("/api/config", headers=alice).json()
    assert alice_cfg["model"] == "alice-model"
    assert alice_cfg["base_url"] == "https://alice.example.ai/v1"
    bob_cfg = client.get("/api/config", headers=bob).json()
    assert bob_cfg["model"] == "bob-model"

    # Connections are listed only for their owner.
    alice_conns = client.get("/api/ai/connections", headers=alice).json()["items"]
    bob_conns = client.get("/api/ai/connections", headers=bob).json()["items"]
    assert len(alice_conns) == 1 and len(bob_conns) == 1
    assert alice_conns[0]["id"] != bob_conns[0]["id"]
    assert alice_conns[0]["key_present"] is True
    assert "api_key" not in alice_conns[0]

    # Bob cannot delete Alice's connection.
    r = client.delete(f"/api/ai/connections/{alice_conns[0]['id']}", headers=bob)
    assert r.status_code == 404
    assert client.get("/api/config", headers=alice).json()["configured"] is True

    # Clearing is per-user.
    r = client.post("/api/config", json={"clear": True}, headers=alice)
    assert r.status_code == 200
    assert client.get("/api/config", headers=alice).json()["configured"] is False
    assert client.get("/api/config", headers=bob).json()["configured"] is True


def test_user_config_validation_and_key_preservation():
    _reset_server_default()
    headers, _ = _auth("ai-validate@example.com")
    r = client.post("/api/config", json={"base_url": "http://example.com/v1", "model": "m"}, headers=headers)
    assert r.status_code == 400
    r = client.post("/api/config", json={"base_url": "https://user:pass@example.ai/v1", "model": "m"}, headers=headers)
    assert r.status_code == 400
    r = client.post("/api/config", json={"base_url": "https://ok.example.ai/v1", "model": ""}, headers=headers)
    assert r.status_code in (400, 422)

    r = client.post("/api/config", json={"base_url": "https://ok.example.ai/v1", "model": "m1", "api_key": "secret-key"}, headers=headers)
    assert r.status_code == 200
    assert r.json()["key_present"] is True
    # Omitting the key keeps the stored one; rotating replaces it.
    r = client.post("/api/config", json={"base_url": "https://ok.example.ai/v1", "model": "m2"}, headers=headers)
    assert r.json()["key_present"] is True
    r = client.post("/api/config", json={"base_url": "https://ok.example.ai/v1", "model": "m2", "api_key": "rotated-key"}, headers=headers)
    assert r.json()["key_present"] is True
    assert "rotated-key" not in r.text


def test_server_default_used_when_no_user_connection(monkeypatch):
    _reset_server_default()
    headers, _ = _auth("ai-default@example.com")
    with _config_lock:
        _config["base_url"] = "https://server-default.example.ai/v1"
        _config["model"] = "server-model"
    try:
        cfg = client.get("/api/config", headers=headers).json()
        assert cfg["source"] == "server_default"
        assert cfg["base_url"] == "https://server-default.example.ai/v1"
    finally:
        _reset_server_default()


def test_ai_connection_test_marks_status(monkeypatch):
    from types import SimpleNamespace

    _reset_server_default()
    headers, _ = _auth("ai-testconn@example.com")
    client.post("/api/config", json={"base_url": "https://provider.example.ai/v1", "model": "m", "api_key": "k"}, headers=headers)

    class FakeOpenAI:
        def __init__(self, **kwargs):
            self.chat = SimpleNamespace(completions=SimpleNamespace(create=lambda **request: SimpleNamespace(
                model=request["model"], choices=[SimpleNamespace(message=SimpleNamespace(content="PATCHPILOT_CONNECTION_OK"))]
            )))

    monkeypatch.setattr("app.OpenAI", FakeOpenAI)
    r = client.post("/api/config/test", headers=headers)
    assert r.status_code == 200, r.text
    assert r.json()["provider"] == "custom"
    assert r.json()["source"] == "user_connection"
    conns = client.get("/api/ai/connections", headers=headers).json()["items"]
    assert conns[0]["last_test_status"] == "ok"
