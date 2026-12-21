from fastapi.testclient import TestClient

from app import app, _config, _config_lock

client = TestClient(app)


def setup_function():
    with _config_lock:
        _config["api_key"] = ""
        _config["model"] = ""
        _config["base_url"] = "https://api.example.ai/v1"


_auth_counter = [0]


def _get_auth_headers():
    _auth_counter[0] += 1
    email = f"testapp{_auth_counter[0]}@example.com"
    response = client.post("/api/auth/register", json={"email": email, "password": "password123"})
    if response.status_code == 400:
        response = client.post("/api/auth/login", json={"email": email, "password": "password123"})
    assert response.status_code in (200, 201), response.text
    return {"Authorization": f"Bearer {response.json()['token']}"}


def test_health():
    response = client.get("/api/health")
    assert response.status_code == 200
    assert response.json()["status"] == "ok"


def test_homepage_serves_product_ui():
    response = client.get("/")
    assert response.status_code == 200
    assert "PatchPilot" in response.text
    assert "Don't trust the patch" in response.text
    assert "Connect a model" in response.text
    assert "Nebius" not in response.text
    assert "Nemotron" not in response.text


def test_demo_analysis_is_explicitly_unverified():
    response = client.post("/api/analyze", headers=_get_auth_headers(), json={
        "description": "The checkout discount total is wrong for multiple items.",
        "code": "def calculate_total(prices, discount):\\n    return sum(prices)",
        "language": "python",
        "mode": "demo",
    })
    assert response.status_code == 200
    data = response.json()
    assert data["mode"] == "demo"
    assert data["verification"]["executed"] is False
    assert data["verification"]["label"] == "NOT RUN"
    assert "patch_review" in data
    assert len(data["provenance"]["input_sha256"]) == 64
    assert len(data["provenance"]["patch_sha256"]) == 64
    assert data["challenge_review"]["status"] == "NOT RUN IN DEMO"
    assert data["patch_review"]["status"] in {"REVIEW REQUIRED", "NO HEURISTIC FLAGS", "NO PATCH"}
    assert "not" in data["risks"][1].lower() or "no code" in data["risks"][1].lower()


def test_connection_test_requires_configuration():
    response = client.post("/api/config/test", headers=_get_auth_headers())
    assert response.status_code == 503


def test_live_mode_requires_configuration():
    response = client.post("/api/analyze", headers=_get_auth_headers(), json={
        "description": "A sufficiently detailed bug report.",
        "code": "print('hello')",
        "language": "python",
        "mode": "live",
    })
    assert response.status_code == 503


def test_config_never_returns_api_key():
    headers = _get_auth_headers()
    response = client.post("/api/config", headers=headers, json={
        "api_key": "secret-example",
        "base_url": "https://api.example.ai/v1",
        "model": "example/model",
    })
    assert response.status_code == 200
    assert "api_key" not in response.json()
    assert "secret-example" not in response.text
    assert client.get("/api/config", headers=headers).json()["configured"] is True


def test_rejects_insecure_remote_base_url():
    response = client.post("/api/config", headers=_get_auth_headers(), json={
        "api_key": "secret-example",
        "base_url": "http://example.com/v1",
        "model": "example/model",
    })
    assert response.status_code == 400


def test_allows_local_openai_compatible_endpoint():
    response = client.post("/api/config", headers=_get_auth_headers(), json={
        "base_url": "http://localhost:11434/v1",
        "model": "qwen3:8b",
    })
    assert response.status_code == 200
    assert response.json()["configured"] is True
    assert response.json()["key_present"] is False


def test_allows_any_https_compatible_endpoint():
    response = client.post("/api/config", headers=_get_auth_headers(), json={
        "api_key": "secret-example",
        "base_url": "https://models.example.org/v1",
        "model": "provider/model-name",
    })
    assert response.status_code == 200
    assert response.json()["configured"] is True


def test_rejects_credentials_embedded_in_endpoint_url():
    response = client.post("/api/config", headers=_get_auth_headers(), json={
        "api_key": "secret-example",
        "base_url": "https://user:password@models.example.org/v1",
        "model": "provider/model-name",
    })
    assert response.status_code == 400


def test_connection_test_reports_success_without_key_leak(monkeypatch):
    from types import SimpleNamespace

    with _config_lock:
        _config["api_key"] = "test-secret"
        _config["model"] = "example-model"
        _config["base_url"] = "https://api.example.ai/v1"

    class FakeOpenAI:
        def __init__(self, **kwargs):
            self.chat = SimpleNamespace(
                completions=SimpleNamespace(
                    create=lambda **request: SimpleNamespace(
                        model=request["model"],
                        choices=[SimpleNamespace(message=SimpleNamespace(content="PATCHPILOT_CONNECTION_OK"))],
                    )
                )
            )

    monkeypatch.setattr("app.OpenAI", FakeOpenAI)
    response = client.post("/api/config/test", headers=_get_auth_headers())
    assert response.status_code == 200
    data = response.json()
    assert data["ok"] is True
    assert data["model"] == "example-model"
    assert data["response_preview"] == "PATCHPILOT_CONNECTION_OK"
    assert "test-secret" not in response.text


def test_connection_test_disabled_on_public_deployment(monkeypatch):
    monkeypatch.setenv("PATCHPILOT_ALLOW_RUNTIME_CONFIG", "false")
    response = client.post("/api/config/test", headers=_get_auth_headers())
    assert response.status_code == 403


def test_config_reports_runtime_configuration_policy(monkeypatch):
    monkeypatch.setenv("PATCHPILOT_ALLOW_RUNTIME_CONFIG", "false")
    response = client.get("/api/config", headers=_get_auth_headers())
    assert response.status_code == 200
    assert response.json()["runtime_config_allowed"] is False
    assert "api_key" not in response.json()


def test_live_analysis_runs_two_passes_and_reports_provenance(monkeypatch):
    import json
    from types import SimpleNamespace

    with _config_lock:
        _config["api_key"] = "test-secret"
        _config["model"] = "example-model"
        _config["base_url"] = "https://api.example.ai/v1"

    responses = [
        {
            "root_cause": "The function rounds each item before summing.",
            "patch": "--- a/example.py\\n+++ b/example.py\\n@@ -1 +1 @@\\n-old = round(value, 2)\\n+new = value\\n",
            "regression_test": "def test_rounding():\\n    assert calculate([1.005]) == 1.005\\n",
            "assumptions": ["The business rule rounds only once."],
            "risks": ["Confirm currency precision rules."],
            "next_steps": ["Run the proposed regression test in an isolated environment."],
        },
        {
            "verdict": "REVISE",
            "findings": ["The patch may change callers that expect rounded values."],
            "missing_tests": ["Add a multi-item boundary case."],
            "rationale": "The patch does not establish the expected return contract.",
        },
    ]

    class FakeOpenAI:
        def __init__(self, **kwargs):
            self.calls = 0
            self.chat = SimpleNamespace(completions=SimpleNamespace(create=self.create))

        def create(self, **kwargs):
            index = self.calls
            self.calls += 1
            return SimpleNamespace(
                model=kwargs["model"],
                choices=[SimpleNamespace(message=SimpleNamespace(content=json.dumps(responses[index])))],
            )

    monkeypatch.setattr("app.OpenAI", FakeOpenAI)
    response = client.post("/api/analyze", headers=_get_auth_headers(), json={
        "description": "The output rounds too early.",
        "code": "def calculate(value):\\n    return round(value, 2)",
        "language": "python",
        "mode": "live",
        "challenge": True,
    })
    assert response.status_code == 200
    data = response.json()
    assert data["mode"] == "live"
    assert data["challenge_review"]["status"] == "COMPLETED"
    assert data["challenge_review"]["verdict"] == "REVISE"
    assert data["patch_review"]["status"] in {"NO HEURISTIC FLAGS", "REVIEW REQUIRED"}
    assert data["verification"]["label"] == "NOT RUN"
    assert len(data["provenance"]["input_sha256"]) == 64
    assert len(data["provenance"]["patch_sha256"]) == 64


def test_live_analysis_disabled_even_if_server_key_is_configured(monkeypatch):
    monkeypatch.setenv("PATCHPILOT_ALLOW_LIVE_INFERENCE", "false")
    with _config_lock:
        _config["api_key"] = "test-secret"
        _config["model"] = "example-model"
        _config["base_url"] = "https://api.example.ai/v1"
    response = client.post("/api/analyze", headers=_get_auth_headers(), json={
        "description": "A sufficiently detailed bug report.",
        "code": "print('hello')",
        "language": "python",
        "mode": "live",
    })
    assert response.status_code == 403
    assert "disabled" in response.json()["detail"].lower()


def test_connection_test_disabled_when_live_inference_is_off(monkeypatch):
    monkeypatch.setenv("PATCHPILOT_ALLOW_LIVE_INFERENCE", "false")
    with _config_lock:
        _config["api_key"] = "test-secret"
        _config["model"] = "example-model"
        _config["base_url"] = "https://api.example.ai/v1"
    response = client.post("/api/config/test", headers=_get_auth_headers())
    assert response.status_code == 403


def test_config_exposes_live_inference_policy_without_secrets(monkeypatch):
    monkeypatch.setenv("PATCHPILOT_ALLOW_LIVE_INFERENCE", "false")
    response = client.get("/api/config", headers=_get_auth_headers())
    assert response.status_code == 200
    assert response.json()["live_inference_allowed"] is False
    assert "api_key" not in response.json()
