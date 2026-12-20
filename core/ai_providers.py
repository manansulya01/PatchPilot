from __future__ import annotations

import os
from typing import Any
from urllib.parse import urlparse


PROVIDER_PRESETS: dict[str, dict[str, Any]] = {
    "ollama": {
        "label": "Ollama (local OpenAI-compatible)",
        "base_url": "http://localhost:11434/v1",
        "requires_key": False,
        "supports_model_discovery": True,
        "discovery_path": "/models",
        "local_first": True,
    },
    "openai": {
        "label": "OpenAI",
        "base_url": "https://api.openai.com/v1",
        "requires_key": True,
        "supports_model_discovery": True,
        "discovery_path": "/models",
        "local_first": False,
    },
    "gemini": {
        "label": "Gemini (OpenAI-compatible endpoint)",
        "base_url": "https://generativelanguage.googleapis.com/v1beta/openai",
        "requires_key": True,
        "supports_model_discovery": True,
        "discovery_path": "/models",
        "local_first": False,
    },
    "custom": {
        "label": "Custom OpenAI-compatible endpoint",
        "base_url": "",
        "requires_key": False,
        "supports_model_discovery": True,
        "discovery_path": "/models",
        "local_first": False,
    },
}


def classify_provider(base_url: str) -> str:
    """Best-effort provider classification from an endpoint URL (metadata only)."""
    try:
        host = (urlparse(base_url or "").hostname or "").lower()
    except Exception:
        return "custom"
    if host in {"localhost", "127.0.0.1", "::1"}:
        return "ollama"
    if "11434" in (base_url or ""):
        return "ollama"
    if host == "api.openai.com":
        return "openai"
    if "generativelanguage.googleapis.com" in host:
        return "gemini"
    return "custom"


def provider_info(base_url: str, *, key_present: bool = False) -> dict[str, Any]:
    provider = classify_provider(base_url)
    preset = PROVIDER_PRESETS[provider]
    return {
        "provider": provider,
        "label": preset["label"],
        "requires_key": preset["requires_key"],
        "key_present": bool(key_present),
        "supports_model_discovery": preset["supports_model_discovery"],
        "discovery_path": preset["discovery_path"],
        "local_first": preset["local_first"],
        "presets": {
            name: {
                "label": values["label"],
                "base_url": values["base_url"],
                "requires_key": values["requires_key"],
                "local_first": values["local_first"],
            }
            for name, values in PROVIDER_PRESETS.items()
        },
    }


def live_validation_enabled() -> bool:
    return os.getenv("PATCHPILOT_LIVE_AI_VALIDATION", "").strip().lower() in {"1", "true", "yes", "on"}
