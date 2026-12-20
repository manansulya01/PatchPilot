# PatchPilot 0.5.0 — Release Delivery Report

- **Date:** 2026-12-20
- **Branch:** `product/autonomous-maintenance-engine` (PR #5, open and unmerged; `main` untouched)
- **Migrations:** `0001_baseline` → `0011_notifications` (unchanged in 0.5.0)
- **External changes:** none committed (no secrets, tokens, databases, or generated sensitive data)

## Delivered lifecycle

Repository → Scan → Finding → Investigation → Repair Plan → Candidate Patch →
Validation → Isolated Verification → Human Approval → Pull Request →
Continuous Monitoring (scheduled scans, health trends, notifications).

| Milestone | Commit | CI |
|---|---|---|
| M4 backend hardening (migrations, auth, audit, durable scans) | `9c22f3b` | success |
| M5 GitHub integration foundations | `9d1d1fb`, `7c45b80` | success |
| M5 webhook reliability (retry worker, stale recovery, dead-letter) | `0b43e11`, `bb453c2` | success |
| M5 hardening (rate-limit/timeout typing, rename reconciliation, askpass) | `0da4970` | success |
| M6 investigations (+ comparison, UI, evidence-bound AI explanation) | `51aae45`, `3a518c6`, `9e7890e` | success |
| M7 repair planning | `704f9d4` | success |
| M8 candidate patches (generation/validation/rollback) | `875dc21` | success |
| M9 isolated verification (Docker + labelled local-copy backends) | `e9b7925` | success |
| M10 approval-gated PR automation | `f17cdfd` | success |
| M11 scheduled scans + health trends | `1e910cd` | success |
| M12 notifications + maintenance policies | `3073c5b` | success |
| M13 pipeline status | `5b2932a` | success |
| M14 readiness/metrics/HSTS/container-user | `6296b3c` | success |
| M15 deployment packaging (Docker/compose/Render) | `35fce7e` | success |
| M16 final validation + 0.4.0 report | `82b40f5` | success (`48294610101`) |
| 0.5.0 V5.1 audit + security hardening | `9d1d55d` | success (`50641946567`) |
| 0.5.0 V5.2 provider registry + Ollama live validation | `73bcf25` | success (`50642489436`) |
| 0.5.0 V5.3 sandbox hardening + E2E + benchmarks | `f220273` | success (`50642831013`) |
| 0.5.0 RC assembly (UX auth states, version, changelog) | `d5234b0` | success (`50643265395`) |
| 0.5.0 P1 audit + sandbox/patch integrity + atomic claims | `cc72cdd` | success (`50645535708`) |
| 0.5.0 P2 operations/topologies + worker entrypoint | `ffd3e05` | success (`50645848589`) |
| 0.5.0 final validation + report refresh | final commit on this branch | see PR checks |

## Validation evidence (2026-12-20, 0.5.0 cycle)

| Check | Result |
|---|---|
| Full local test suite (all test files, run in batches) | **163 passed, 1 skipped** in final-sweep batches (security 401/413/429, sandbox tamper/symlink-simulated, providers, E2E lifecycle all green); PG-only test counted separately below |
| Security regressions | unauthenticated config/analyze → 401; oversized body → 413; registration limit → 429; DNS-rebinding webhook → FAILED with no transport call; tampered patch text → verification BLOCKED (hash mismatch) |
| Live Ollama validation (gated) | **2 passed, 1 skipped** against local Ollama 0.40.23 (discovery + chat JSON); re-validated in final sweep |
| PostgreSQL migrations/init | **4 passed** against real `postgres:16-alpine` in final sweep (full Alembic chain + CRUD); schema unchanged since 0.4.0 |
| Docker image build + smoke | rebuilt `patchpilot:p2` (366MB); `GET /api/ready` 200 ready (DB ok, migrations at head) |
| Docker verification backend end-to-end | **live-validated this cycle**: baseline FAILED (exit 1) → patched PASSED (exit 0), `docker_container`, source unchanged, zero leftover containers |
| Local-copy verification acceptance | deliberately failing test fails baseline / passes patched; timeout typed `TIMED_OUT`; discarded/tampered patches `BLOCKED` |
| Atomic job claims | sequential double-claim probes: first wins, second no-op (scans + webhooks) |
| Static checks | `python -m compileall -q app.py core tests` pass; `node --check static/app.js` pass |

## Honest limitations / live-validation gaps

- **Live GitHub validation not performed:** no real GitHub App/OAuth/PAT
  credentials or webhook deliveries were available. PR creation, sync, and
  webhooks are validated with mocked clients/transports and local git
  fixtures only. Procedure: `docs/GITHUB_LIVE_VALIDATION.md`.
- **Live AI validation (paid providers) not performed:** `OPENAI_API_KEY`/
  `GEMINI_API_KEY` env vars were present but deliberately not exercised (no
  spend authorization). **Local Ollama was live-validated** (discovery + chat).
- **Docker daemon unavailable** during the 0.5.0 session: sandbox argv is
  unit-tested; runtime re-validation pending daemon availability.
- **Verification in the app container:** the Docker backend needs Docker API
  access from the app host; mounting the host socket into the app container
  is deliberately not wired into the shipped Dockerfile/Compose.
- **Candidate patches** cover deterministic dependency-manifest bumps
  (requirements/package.json/quoted pins) only; no lockfile regeneration.
- **Notifications** support one severity threshold and generic HTTPS
  webhooks; no email/Slack providers, no signed payloads. DNS-rebinding
  guard resolves at dispatch time (TOCTOU residual documented).
- Continuous maintenance has scheduled scans + trends; CI-failure ingestion
  and post-merge regression monitoring remain planned (ROADMAP Phase 5/6).
- Rate limits are per-process; body cap uses `Content-Length` (chunked
  residual). See `docs/SECURITY_VALIDATION.md`.

## How to run

See `README.md` and `docs/DEPLOYMENT.md`. Quick start:

```powershell
python -m venv .venv
.\.venv\Scripts\pip install -r requirements.txt
.\.venv\Scripts\python -m pytest -q
.\.venv\Scripts\uvicorn app:app --host 127.0.0.1 --port 8000
```

Or with Docker: `docker compose up -d --build` (set secrets in `.env` first).
