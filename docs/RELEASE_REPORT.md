# PatchPilot 0.4.0 — Release Delivery Report

- **Date:** 2026-12-09
- **Branch:** `product/autonomous-maintenance-engine` (PR #5, open and unmerged; `main` untouched)
- **Migrations:** `0001_baseline` → `0011_notifications`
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
| M16 final validation + this report | final commit on this branch | see PR checks |

## Validation evidence (2026-12-09)

| Check | Result |
|---|---|
| Full local test suite (all 23 test files, run in batches) | **159 passed, 1 skipped** (PostgreSQL test, validated separately below), 5 warnings |
| PostgreSQL migrations/init (`postgres:16-alpine` via Docker, `PATCHPILOT_TEST_DATABASE_URL`) | **1 passed** — full Alembic chain + basic CRUD on real PostgreSQL |
| Docker image build (`patchpilot:m15`, 365MB) + smoke | build exit 0; `GET /api/ready` 200 `ready` (DB ok, migrations at head `0011_notifications`); `POST /api/auth/register` 201 |
| Docker verification backend end-to-end | baseline run **FAILED**, patched run **PASSED** (`runner_kind=docker_container`, exit 0), original source unchanged |
| Local-copy verification acceptance | deliberately failing test fails baseline / passes patched; timeout typed `TIMED_OUT`; discarded patches `BLOCKED` |
| Static checks | `python -m compileall -q app.py core tests` pass; `node --check static/app.js` pass |
| YAML configs | `docker-compose.yml`, `render.yaml`, `.github/dependabot.yml` parse OK |
| GitHub CI (Tests workflow, per milestone) | success on every pushed milestone commit (latest verified before this report) |

## Honest limitations / live-validation gaps

- **Live GitHub validation not performed:** no real GitHub App/OAuth/PAT
  credentials or webhook deliveries were available. PR creation, sync, and
  webhooks are validated with mocked clients/transports and local git
  fixtures only.
- **Live AI validation not performed:** AI explanations follow the existing
  OpenAI-compatible flow and are tested with fakes; no provider was called.
- **Verification in the app container:** the Docker backend needs Docker API
  access from the app host; mounting the host socket into the app container
  is deliberately not wired into the shipped Dockerfile/Compose.
- **Candidate patches** cover deterministic dependency-manifest bumps
  (requirements/package.json/quoted pins) only; no lockfile regeneration.
- **Notifications** support one severity threshold and generic HTTPS
  webhooks; no email/Slack providers, no signed payloads.
- Continuous maintenance has scheduled scans + trends; CI-failure ingestion
  and post-merge regression monitoring remain planned (ROADMAP Phase 5/6).

## How to run

See `README.md` and `docs/DEPLOYMENT.md`. Quick start:

```powershell
python -m venv .venv
.\.venv\Scripts\pip install -r requirements.txt
.\.venv\Scripts\python -m pytest -q
.\.venv\Scripts\uvicorn app:app --host 127.0.0.1 --port 8000
```

Or with Docker: `docker compose up -d --build` (set secrets in `.env` first).
