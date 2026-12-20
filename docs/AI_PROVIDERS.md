# AI Provider Guide

PatchPilot's "live mode" talks to any OpenAI-compatible chat-completions
endpoint. No provider-specific SDK is required; credentials stay in server
memory (runtime config) or environment variables and are never returned by
the API.

## Presets (surfaced in `GET /api/config` → `provider.presets`)

| Provider | Base URL | Key required | Model discovery | Local-first |
|---|---|---|---|---|
| Ollama | `http://localhost:11434/v1` | No | `GET /models` | Yes |
| OpenAI | `https://api.openai.com/v1` | Yes | `GET /models` | No |
| Gemini | `https://generativelanguage.googleapis.com/v1beta/openai` | Yes | `GET /models` | No |
| Custom | operator-provided HTTPS (or localhost HTTP) | Optional | `GET /models` if supported | No |

`classify_provider()` maps an endpoint URL to a preset for metadata only;
classification never gates behavior. HTTP is accepted only for loopback
endpoints; credentials embedded in URLs are rejected.

## Roles

AI is assistive only. Deterministic systems own the facts; model output is
untrusted data:

1. **Debug analysis** (`POST /api/analyze`, live mode + optional challenge pass)
2. **Investigation explanation** (grounded strictly in collected evidence;
   returns grounding counts; never claims verification)

Repair planning and patch generation are deterministic (no model in the
loop), so there is no model path that can emit commands for execution.
Proposed patches from analysis pass `patch_guard` heuristic preflight and
are labeled NOT RUN.

## Validation status

- **Live Ollama: validated 2026-12-20** on this machine (Ollama 0.40.23,
  local GGUF model): model discovery + chat completion via the gated suite
  `tests/test_ai_providers.py` with `PATCHPILOT_LIVE_AI_VALIDATION=true`.
  In CI/default runs these tests skip.
- **OpenAI/Gemini: mocked only.** Env keys were present but not exercised
  (no spend authorization). To validate: set `PATCHPILOT_LIVE_AI_BASE_URL`,
  `PATCHPILOT_LIVE_AI_MODEL`, optionally `PATCHPILOT_LIVE_AI_API_KEY`, then
  enable the gate above.
- Prompt-injection posture: repository content is framed as untrusted data
  in every prompt; outputs are validated structurally before use.
