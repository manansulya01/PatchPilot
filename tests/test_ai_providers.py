import os

import httpx
import pytest

from core.ai_providers import PROVIDER_PRESETS, classify_provider, live_validation_enabled, provider_info


def _ollama_reachable(base_url: str, timeout: float = 5.0) -> bool:
    try:
        with httpx.Client(timeout=timeout) as client:
            resp = client.get(base_url.rstrip("/") + "/models")
        return resp.status_code == 200
    except Exception:
        return False


@pytest.mark.skipif(not live_validation_enabled(), reason="Set PATCHPILOT_LIVE_AI_VALIDATION=true to run live provider validation")
def test_live_ollama_model_discovery_and_chat():
    base_url = os.getenv("PATCHPILOT_LIVE_AI_BASE_URL", "http://localhost:11434/v1").strip() or "http://localhost:11434/v1"
    model = os.getenv("PATCHPILOT_LIVE_AI_MODEL", "").strip()
    if not _ollama_reachable(base_url):
        pytest.skip(f"Ollama endpoint unreachable at {base_url}")
    with httpx.Client(timeout=10.0) as client:
        models_resp = client.get(base_url.rstrip("/") + "/models")
    assert models_resp.status_code == 200
    available = [entry.get("id") for entry in (models_resp.json() or {}).get("data", [])]
    assert available, "Ollama reported no models"
    chosen = model if model in available else available[0]
    assert classify_provider(base_url) == "ollama"
    assert provider_info(base_url)["local_first"] is True

    with httpx.Client(timeout=120.0) as client:
        chat = client.post(
            base_url.rstrip("/") + "/chat/completions",
            json={
                "model": chosen,
                "messages": [
                    {"role": "system", "content": "Reply with valid JSON only: {\"ok\": true}"},
                    {"role": "user", "content": "Reply with {\"ok\": true}"},
                ],
                "temperature": 0,
                "max_tokens": 64,
            },
        )
    assert chat.status_code == 200, chat.text[:300]
    content = chat.json()["choices"][0]["message"]["content"]
    assert "ok" in content.lower()


def test_provider_presets_and_classification():
    assert PROVIDER_PRESETS["ollama"]["requires_key"] is False
    assert PROVIDER_PRESETS["ollama"]["local_first"] is True
    assert PROVIDER_PRESETS["openai"]["requires_key"] is True
    assert classify_provider("http://localhost:11434/v1") == "ollama"
    assert classify_provider("https://api.openai.com/v1") == "openai"
    assert classify_provider("https://generativelanguage.googleapis.com/v1beta/openai") == "gemini"
    assert classify_provider("https://models.example.org/v1") == "custom"
    info = provider_info("http://localhost:11434/v1", key_present=False)
    assert info["provider"] == "ollama"
    assert info["supports_model_discovery"] is True
    assert "gemini" in info["presets"]


@pytest.mark.skipif(not live_validation_enabled(), reason="Set PATCHPILOT_LIVE_AI_VALIDATION=true to run live provider validation")
def test_live_openai_compatible_endpoint_if_configured():
    base_url = os.getenv("PATCHPILOT_LIVE_AI_BASE_URL", "").strip()
    api_key = os.getenv("PATCHPILOT_LIVE_AI_API_KEY", "").strip()
    model = os.getenv("PATCHPILOT_LIVE_AI_MODEL", "").strip()
    if not (base_url and model):
        pytest.skip("PATCHPILOT_LIVE_AI_BASE_URL/MODEL not set for live validation")
    with httpx.Client(timeout=60.0) as client:
        resp = client.post(
            base_url.rstrip("/") + "/chat/completions",
            headers={"Authorization": f"Bearer {api_key}"} if api_key else {},
            json={
                "model": model,
                "messages": [{"role": "user", "content": "Reply with the single word: ok"}],
                "temperature": 0,
                "max_tokens": 16,
            },
        )
    assert resp.status_code == 200, resp.text[:300]
