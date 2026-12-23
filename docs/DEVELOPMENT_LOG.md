# PatchPilot Development Log

## Milestone 1 - Complete repository intelligence (initial pass)

- Date: 2026-12-01 (local development)
- Milestone name: Milestone 1 - Complete repository intelligence
- Implemented features:
  - Expanded repository manifest parsing for Python: `requirements*.txt` / `requirements*.in` variants (broadened), `pyproject.toml` (PEP 621, PEP 735 `dependency-groups`, Poetry deps/groups), `setup.cfg` (`install_requires`, extras), `Pipfile`, plus detection of `setup.py` as incomplete/static-only.
  - Expanded lockfile interpretation: `package-lock.json` / `npm-shrinkwrap.json` (v1/v2/v3), `yarn.lock` (v1/berry conservative), `pnpm-lock.yaml` (when PyYAML available), `Pipfile.lock`, `uv.lock`, `poetry.lock`, `pdm.lock` where applicable.
  - Dependency scope classification: `DIRECT`, `TRANSITIVE` (only when lockfile evidence supports, e.g. npm lockfile v1 nested), and `UNKNOWN` when evidence is insufficient (no false transitive claims; truncated inventories force `UNKNOWN` for unmatched resolved packages).
  - Workspace/monorepo signals: npm workspaces in `package.json`, `pnpm-workspace.yaml`, `lerna.json`, `nx.json`, `turbo.json`, `uv` workspace patterns, Poetry package patterns recorded in inventory output.
  - Detection/reporting of unsupported manifests (e.g. `pom.xml`, `go.mod`) and incomplete parsing cases (setup.py, malformed files, reference files like `-r`) in structured output.
  - Structured inventory additions: `schema_version`, `workspaces`, `unsupported_manifests`, `incomplete` (bounded), improved limitations text and traceable evidence on dependencies.
- Files changed:
  - `repository_scanner.py` (major expansion)
  - `dependency_scope.py` (scope model: DIRECT/TRANSITIVE/UNKNOWN with evidence rules)
  - `tests/test_dependency_scope.py` (updated expectations)
  - `tests/test_repository_scanner_milestone1.py` (new)
- Tests executed:
  - `.venv\Scripts\python.exe -m pytest -q`
- Test results:
  - 61 passed, 1 warning (Starlette TestClient deprecation warning from transitive dependency) in local run.
- Commit SHA:
  - `4ba20f7` (milestone code), `8f075f2` (log SHA record), `46617512850` CI run confirmed green for pushed branch.
- CI result:
  - GitHub Actions `Tests` run `46617512850` (pull_request, product/autonomous-maintenance-engine) completed: **success**.
- Known limitations:
  - Yarn/pnpm parsing is conservative; direct/transitive classification is not inferred from those lockfiles alone in many cases.
  - npm constraint ranges are not evaluated (recorded as `UNKNOWN`) to avoid false compatibility claims.
  - Setup.py is detected but not executed or statically deeply analyzed.
  - Workspace members are scanned if present under root via filesystem walk, but external/out-of-root workspace expansion is not performed.
- Next milestone:
  - Milestone 2 - Maintenance findings engine (structured findings with evidence, dedupe, lifecycle).
## Milestone 2 - Maintenance findings engine (initial pass)

- Date: 2026-12-01 (local development)
- Milestone name: Milestone 2 - Maintenance findings engine
- Implemented features:
  - Added versioned findings schema (`schema_version` 1.0) with stable deterministic IDs, categories, severity/confidence, evidence, source files, explanation, recommended action, verification status, first/last detected timestamps, and status.
  - Deterministic findings engine (`findings.engine.build_findings`) consuming repository inventory and optional dependency update/advisory inputs.
  - Detection for: outdated dependencies (from registry comparison input), invalid/outside-declared constraints, missing lockfiles (evidence-based), malformed lockfiles/manifests, unsupported manifests, incomplete/truncated inventory, missing/broken test configuration signals (low confidence where appropriate), missing GitHub Actions workflow signal (low confidence/info), and basic unsupported runtime constraint signal.
  - Security advisory integration: normalized advisory input support in engine; OSV opt-in client (`findings.advisories.query_osv_for_resolved_dependencies`) with timeout/size/error handling and tests. No vulnerability finding is created without an advisory match.
  - CLI: `scripts/scan_repository.py --findings` generates `findings_report`.
- Files changed:
  - `findings/__init__.py`, `findings/schema.py`, `findings/engine.py`, `findings/advisories.py`
  - `scripts/scan_repository.py`
  - `tests/test_findings_engine.py`, `tests/test_findings_milestone2.py`, `tests/test_advisories.py`
  - `docs/FINDINGS_SCHEMA.md`, `README.md`, `docs/ROADMAP.md`, `.github/workflows/tests.yml`
- Tests executed:
  - `.venv\Scripts\python.exe -m compileall -q app.py patch_guard.py dependency_scope.py dependency_updates.py repository_scanner.py findings tests scripts`
  - `.venv\Scripts\python.exe -m pytest -q`
- Test results:
  - 79 passed, 1 warning (Starlette TestClient deprecation warning).
- Commit SHA:
  - `d7579aa` (milestone code commit)
- CI result:
  - GitHub Actions `Tests` run `46628707285` (pull_request) completed: **success**.
- Known limitations:
  - Advisory integration currently includes OSV opt-in client and normalized advisory ingestion; GitHub Advisory DB/npm audit/PyPI-specific advisory enrichment not fully integrated yet.
  - Findings are generated per-scan; persistence/dedup lifecycle across scans is planned for Milestone 4.
  - Test/CI/runtime detections are conservative and evidence-based; low-confidence signals are labeled accordingly.
- Next milestone:
  - Milestone 3 - Repository dashboard and user experience (real backend-backed UI).


## Milestone 3 - Repository dashboard and UX (with Milestone 4 persistence/API foundations)

- Date: 2026-12-01 (local development)
- Milestone name: Milestone 3 (+ Milestone 4 foundations)
- Implemented features:
  - SQLite persistence foundation (`core/db.py`, `core/store.py`) with schema migrations, repositories/scans/findings tables, and per-test DB isolation.
  - Repository intelligence API: dashboard summary, repository CRUD, scan trigger (background task), scan history, findings list/detail with filters/search/pagination.
  - Scan orchestration service (`core/scan_service.py`) wiring scanner + dependency updates + findings engine into persisted scan records and finding lifecycle updates (open/resolved/dismissed preserved).
  - Dashboard UI: repository overview/stats, recent scans, repository workspace with findings/inventory/history tabs, finding detail/evidence viewer, scan trigger, loading/empty/error states; existing debug workspace preserved.
- Files changed:
  - `app.py`, `core/*`, `static/index.html`, `static/app.js`, `static/styles.css`
  - `tests/conftest.py`, `tests/test_repository_api.py`
  - `.github/workflows/tests.yml`, `.gitignore`, docs updates
- Tests executed:
  - `node --check static/app.js`
  - `.venv\Scripts\python.exe -m compileall -q app.py patch_guard.py dependency_scope.py dependency_updates.py repository_scanner.py findings core tests scripts`
  - `.venv\Scripts\python.exe -m pytest -q`
- Test results:
  - 83 passed, 3 warnings (Starlette TestClient deprecation, FastAPI on_event deprecation).
- Commit SHA:
  - `26bcbf0` (milestone code commit)
- CI result:
  - GitHub Actions `Tests` run `46631633018` (pull_request) completed: **success**.
- Known limitations:
  - Local SQLite only; PostgreSQL, full auth/org ownership, retention config, audit logs, and broader Milestone 4 hardening are not complete.
  - Dashboard uses local repository paths (no GitHub App integration yet).
  - Scan runs in-process background task (no dedicated worker queue yet).
  - Finding dismissal/snooze/repair workflows not implemented.
- Next milestone:
  - Complete remaining Milestone 4 backend/persistence requirements, then Milestone 5 GitHub integration.


## Milestone 4 (in progress) - Backend and persistence hardening (partial checkpoint)

- Date: 2026-12-02 (local development)
- Milestone name: Milestone 4 (partial)
- Implemented features:
  - SQLAlchemy-based persistence layer with SQLite default and `PATCHPILOT_DATABASE_URL`/`DATABASE_URL` PostgreSQL compatibility (sqlite fallback), with schema creation via `Base.metadata.create_all` (Alembic migration files not yet added).
  - Auth: local user model, PBKDF2 password hashing, bearer sessions, register/login/logout/me endpoints, audit events for auth/repo/scan actions.
  - Authorization: repository ownership enforced; dashboard and repository endpoints scoped by authenticated user; API tests updated for auth and user isolation.
  - Frontend auth gate added (login/register, token stored in localStorage, Authorization header usage).
- Files changed (key): `core/db.py`, `core/models.py`, `core/store.py`, `app.py`, `requirements.txt`, `static/app.js`, `static/index.html`, `tests/conftest.py`, `tests/test_repository_api.py`.
- Tests executed: `node --check static/app.js`, `python -m compileall ...`, `python -m pytest -q`.
- Test results: 83 passed, 3 warnings.
- Known gaps (remaining Milestone 4 items): full Alembic migration setup + migration tests, structured config module, retention config, expanded audit coverage, backup/recovery docs, API docs (OpenAPI enhancements), and further security hardening.
- Next step: add Alembic baseline migrations and continue through remaining Milestone 4 items, then Milestone 5 GitHub integration.


## 2026-12-02 - Milestone 4 completion checkpoint (Backend and Persistence Hardening)

- Date: 2026-12-02
- Milestone: Milestone 4 (Backend and Persistence Hardening)
- Implemented features:
  - Centralized configuration (`core/config.py`) with env validation and safe defaults (session TTL, login rate limit, audit retention, scan worker, bootstrap admin, registration/CORS).
  - Alembic migrations: `0001_baseline`, `0002_durable_scan_jobs` (scan job fields/params). `init_db` stamps legacy create_all DBs and upgrades to head; preserves existing data.
  - Consistent API error schema via FastAPI exception handlers: `{"error":{"code","message","details","request_id"},"detail":...}` plus validation 422 details.
  - Auth hardening: bearer sessions with expiry, logout/logout-all revocation, login rate limiting, secure bootstrap admin env vars, registration toggle, security headers, optional CORS config.
  - Audit: expanded events (auth register/login/fail/rate_limited/logout/logout-all, repo create/delete, scan queued/completed/failed, audit prune), audit query API with user/admin access control, configurable retention and prune endpoint.
  - Durable scan jobs: DB-queued scans with params, worker thread, heartbeat, stale recovery, startup interrupted-scan requeue/retry; inline mode for deterministic tests.
  - Backup/recovery documentation for SQLite and PostgreSQL (`docs/BACKUP_RECOVERY.md`); API documentation (`docs/API.md`) and OpenAPI tags.
  - Multi-user isolation enforced across repos/scans/findings/audit.
- Files changed/added: `core/config.py`, `core/db.py`, `core/models.py`, `core/store.py`, `core/scan_worker.py`, `core/scan_service.py`, `app.py`, `alembic.ini`, `alembic/env.py`, `alembic/script.py.mako`, `alembic/versions/*`, `tests/conftest.py`, `tests/test_migrations.py`, `tests/test_milestone4_hardening.py`, `tests/test_backup_restore.py`, `docs/API.md`, `docs/BACKUP_RECOVERY.md`, `docs/DEVELOPMENT_LOG.md`, `requirements.txt`.
- Tests executed:
  - `node --check static/app.js` — pass
  - `python -m compileall -q app.py patch_guard.py dependency_scope.py dependency_updates.py repository_scanner.py findings core tests scripts alembic` — pass
  - `python -m pytest -q` — 99 passed, 1 skipped, 5 warnings
  - `python -m pytest tests/test_migrations.py -k "not postgres" -q` — 3 passed
  - `python -m pytest tests/test_migrations.py -k postgres -q` with `PATCHPILOT_TEST_DATABASE_URL=postgresql+psycopg://test:test@127.0.0.1:55434/patchpilot` (Docker postgres:16-alpine) — 1 passed
  - `python -m pytest tests/test_milestone4_hardening.py tests/test_backup_restore.py -q` — 13 passed
- Test results: all listed checks passed; Postgres migration/init validated locally against Docker Postgres. Warnings are pre-existing Starlette/FastAPI deprecations.
- Known issues: scan worker is in-process thread (durable DB queue + recovery, but not a separate distributed worker service); full PostgreSQL validation in CI not configured; frontend still minimal for auth/admin audit management.
- Commit: `9c22f3b9d41a0f078e3a076c006ecaf5ace9f84b`
- CI: GitHub Actions Tests run 46871075692 (pull_request) — success.
- Next step: Milestone 5 — GitHub integration (GitHub App/OAuth, repo connection/sync, webhooks) with mocks/tests where live credentials unavailable.


## 2026-12-02 - Milestone 5 checkpoint (GitHub integration foundations)

- Date: 2026-12-02
- Milestone: Milestone 5 (GitHub integration) - foundation checkpoint
- Implemented features:
  - DB models/migration `0003_github_integration`: GitHub connections (encrypted tokens), repo links, webhook deliveries (durable/dedup), OAuth states.
  - Token encryption (`core/crypto.py`, Fernet; key from `PATCHPILOT_TOKEN_ENCRYPTION_KEY` or local dev key file).
  - GitHub API client (`core/github_api.py`) with httpx, PAT validation, repo listing, OAuth URL/exchange helpers.
  - API endpoints: `/api/github/status`, `/api/github/connect/pat`, `/api/github/oauth/start`, `/api/github/oauth/callback`, `/api/github/disconnect`, `/api/github/repos`, `/api/github/repos/sync`, `/api/github/repos/{link_id}/select`, `/api/webhooks/github`.
  - Webhook signature verification (HMAC SHA256), delivery dedup by delivery ID, durable storage, invalid-signature rejection, basic push-event scan triggering for selected repos with local repository link.
  - Frontend GitHub integration panel (connect PAT, start OAuth, sync, disconnect, repo list/select).
- Files changed/added: `core/config.py`, `core/models.py`, `core/crypto.py`, `core/github_api.py`, `core/github_store.py`, `app.py`, `alembic/versions/0003_github_integration.py`, `static/index.html`, `static/app.js`, `tests/test_github_integration.py`, `requirements.txt`, docs.
- Tests executed: `node --check static/app.js`, `python -m compileall -q app.py core alembic tests`, `python -m pytest -q`.
- Test results: 104 passed, 1 skipped, 5 warnings; node --check and compileall pass.
- Known limitations / not live-validated: no live GitHub App credentials in environment; OAuth/App live flow not validated; repo clone/materialization and full sync deletion/rename handling are partial; webhook retry worker is basic; read/write permission escalation controls for PR milestone not yet implemented.
- Next step: harden M5 (sync edge cases, app install flow, repo materialization, more tests), then Milestone 6 investigation engine.


## 2026-12-06 - Milestone 5 hardening checkpoint

- Date: 2026-12-06
- Milestone: Milestone 5 hardening
- Implemented features:
  - GitHub App installation token flow (JWT RS256) and `/api/github/connect/app`; installation token refresh on sync when expired.
  - Sync hardening: installation-repo listing for app tokens, missing-repo marking as inaccessible (no deletion), audit/error handling.
  - Managed workspace materialization (`core/github_workspace.py`) with safe https/file clone, no token in URL, git askpass, workspace path containment; `/api/github/repos/{link_id}/materialize` creates/links local Repository for scanning.
  - GitHub integration docs (`docs/GITHUB_INTEGRATION.md`).
- Tests executed: node --check static/app.js; python -m compileall -q app.py core tests; python -m pytest -q.
- Test results: 105 passed, 1 skipped, 5 warnings.
- Known limitations: live GitHub App/OAuth/webhook validation requires real credentials/callback/webhook config; clone uses local git and supports https/file; webhook retry/backoff worker is still basic; no write-permission PR flow yet.
- Next step: Milestone 6 investigation engine.


## 2026-12-06 - Milestone 6 foundation checkpoint (investigations)

- Date: 2026-12-06
- Milestone: Milestone 6 (foundation)
- Implemented features:
  - `investigations` table/migration `0004_investigations`.
  - Deterministic investigation service (`core/investigations.py`) collecting facts/evidence/hypotheses/recommendations/unknowns from stored finding + repo files.
  - API endpoints: create/list/get investigations (owner-scoped).
  - Test: investigation created for real scan finding.
- Tests executed: python -m compileall -q app.py core alembic tests; python -m pytest -q.
- Test results: 106 passed, 1 skipped, 5 warnings.
- Known limitations: no investigation UI yet; no AI explanation flow; no comparison view; evidence collection is deterministic/minimal (foundation).
- Next step: expand M6 UI/history/comparisons and continue M7-M10.


## 2026-12-09 - Milestone 5 reliability checkpoint + M6 foundation update

- Date: 2026-12-09
- Milestone: Milestone 5 (webhook reliability) / M6 (foundation)
- Implemented features:
  - Webhook delivery states expanded: `received`, `processing`, `processed`, `failed_retry`, `dead_letter`, `ignored`, `duplicate`; `next_attempt_at`, `locked_at`, attempt tracking.
  - Durable webhook retry: claim/backoff, exponential backoff with jitter, max attempts -> dead letter, stale-processing recovery, audit transitions.
  - Timezone-safe datetime comparisons in webhook retry logic.
- Tests executed: `python -m compileall -q app.py core tests`; `python -m pytest -q` (full).
- Test results: 106 passed, 1 skipped, 5 warnings.
- Commit: `0b43e11` (webhook reliability); CI [48264363537](https://github.com/manansulya01/PatchPilot/actions/runs/48264363537) success (tested SHA `0b43e1172f4a38820b9a7c14f6ab662ea235bf0b`).
- Next step: finish M6 investigation UI/history/comparison, then M7 repair planning.

## 2026-12-09 - M6 investigations UI/AI explanation, webhook retry worker, M5 hardening

- Date: 2026-12-09
- Milestone: Milestone 6 (investigation UI + AI explanation), Milestone 5 (webhook retry worker, rate-limit/timeout handling, rename reconciliation, askpass hardening)
- Implemented features:
  - Investigation comparison endpoint + frontend history/comparison UI.
  - Evidence-bound AI explanation endpoint (POST .../investigations/{id}/explanation): grounded strictly in collected investigation evidence, returns grounding counts, never claims verification; 403 when live inference disabled, 503 when unconfigured.
  - Durable webhook retry worker (core/webhook_worker.py) claiming due deliveries with claim-once semantics; webhook route now delegates to shared process_webhook_delivery.
  - GitHub API client: typed GitHubRateLimitError/GitHubTimeoutError/GitHubTransportError from Retry-After/X-RateLimit headers and httpx failures; configurable PATCHPILOT_GITHUB_API_TIMEOUT_SECONDS; API maps rate-limit=429, timeout=504, transport=502.
  - Repo rename/transfer reconciliation by immutable GitHub repo ID for sync, push webhooks, and repository webhooks (metadata previous_full_name/rename_count, deleted handling).
  - Git materialization: secret-free askpass helper reading token only from subprocess env (no token on disk), credential-embedded clone URLs rejected, token redacted from errors/audit/responses.
- Tests executed: python -m compileall -q app.py core tests; node --check static/app.js; python -m pytest -q (full).
- Test results: 118 passed, 1 skipped, 5 warnings.
- Known limitations: live GitHub App/OAuth/webhook validation still requires real credentials; https askpass validated by unit tests and local file:// materialization, not a live https clone.
- Next step: M7 repair planning.


## 2026-12-09 - Milestone 7 repair planning foundation

- Date: 2026-12-09
- Milestone: Milestone 7 (repair planning)
- Implemented features:
  - epair_plans table/migration  006_repair_plans (status DRAFT, verification NOT_RUN).
  - Deterministic repair plan service (core/repair_plans.py): strategy from recorded evidence only (dependency_update actionable when installed+target versions established; config_review/manual_review with blockers otherwise), planned steps/checks/risks/rollback, evidence refs to finding+investigation.
  - API: POST findings/{key}/repair-plans (optional investigation_id), GET list/get plans (owner-scoped), audit epair_plan.created.
  - Frontend repair-plan section in finding detail (create/list/view). Fixed investigation/repair-plan empty-state and loading-indicator visibility.
- Tests executed: python -m compileall -q app.py core tests; node --check static/app.js; python -m pytest -q (full, twice).
- Test results: 123 passed, 1 skipped, 5 warnings.
- Known limitations: planning only - no candidate patch generation (M8), no execution (M9), no PR automation (M10).
- Next step: M8 candidate patch generation/validation/rollback.


## 2026-12-09 - Milestone 8 candidate patch generation

- Date: 2026-12-09
- Milestone: Milestone 8 (candidate patch generation/validation/rollback)
- Implemented features:
  - `candidate_patches` table/migration `0007_candidate_patches` (patch text + SHA-256, changed files, base commit, validation evidence).
  - Deterministic manifest-bump generation (`core/patches.py`): requirements lines, package.json (prefix-preserving), quoted pyproject-style pins; exact installed-version match required, path-traversal and size guards.
  - Validation: patch-guard heuristic preflight + `git apply --check` in a temporary copy; status GENERATED vs VALIDATION_FAILED. Source tree is never modified during generation.
  - Rollback endpoint discards the candidate patch record (source_modified=false by construction); non-actionable plans -> 409, no matching pin -> 422.
- Tests executed: python -m compileall -q app.py core tests; node --check static/app.js; python -m pytest -q (full, via subprocess capture).
- Test results: 129 passed, 1 skipped, 5 warnings.
- Known limitations: dependency manifest bumps only; no test execution (M9), no PR automation (M10), lockfile regeneration not performed.
- Next step: M9 isolated verification runner.

## 2026-12-09 - Milestone 9 isolated verification foundation

- Date: 2026-12-09
- Milestone: Milestone 9 (isolated verification runner)
- Implemented features:
  - `verification_runs` table/migration `0008_verification_runs` with typed statuses (QUEUED/RUNNING/PASSED/FAILED/TIMED_OUT/BLOCKED/ERROR), bounded stdout/stderr, exit code, duration, environment snapshot, patch SHA-256.
  - Allowlisted checks only (`pytest`, `python_compile`); arbitrary API-supplied commands rejected (400).
  - Disposable-copy execution: repo copied to temp dir (symlinks/oversize refused), patch applied only in copy for patched mode, baseline mode for before/after comparison, scrubbed environment, wall-clock timeout.
  - Backends: docker (ephemeral, network-none, CPU/memory/PID limits, cap-drop ALL, no-new-privileges, read-only rootfs) preferred; local-copy subprocess only with PATCHPILOT_ALLOW_LOCAL_VERIFICATION=true (explicitly not container isolation); otherwise BLOCKED with reason.
  - API + UI: create/list/get verification runs, audit verification.completed; docs/VERIFICATION.md and ROADMAP Phase 4 status.
- Tests executed: compileall; node --check; pytest suites (verification standalone 7 passed incl. baseline FAILED -> patched PASSED, timeout, blocked, discarded-patch, env scrubbing, docker argv shape; remaining files in three batches).
- Test results: 136 passed, 1 skipped, 5 warnings (all test files accounted for across batches).
- Known limitations: synchronous runs; docker image must ship pytest; no dependency installation in verification env; dedicated non-root container user + sandbox escape review pending before untrusted repos.
- Next step: M10 PR automation (human approval gate -> GitHub PR creation via API).

## 2026-12-09 - Milestone 10 approval-gated PR automation

- Date: 2026-12-09
- Milestone: Milestone 10 (PR automation)
- Implemented features:
  - `approvals` + `pull_requests` tables/migration `0009_approvals_pull_requests`.
  - Human approval gate: APPROVED requires a PASSED patched-mode verification (snapshotted run id); latest decision wins; discards/rejections block PR creation.
  - PR creation via GitHub Git Data API (blob/tree/commit/ref/pull) in a disposable patched copy; dry-run PLANNED records make zero GitHub calls; GitHub errors persist FAILED records and map to 429/504/502.
  - GitHubClient repo-scoped methods + connection-token-by-id/link lookup helpers; evidence-first PR body (finding, plan, patch SHA, verification runs, risks, no auto-merge).
  - API + UI approve/dry-run/open-PR actions in finding detail.
- Tests executed: compileall; node --check; pytest batches (new test_pull_requests 5 passed incl. gate, dry-run no-call, live fake-client call order/content, rejection blocks, rate-limit FAILED persistence; candidate/repair/investigation/github/migration batches green).
- Test results: batches green (8 passed + 6 + 9 + 15 passed, 1 skipped PG; full accounting with prior batches = 141 passed, 1 skipped expected in CI).
- Known limitations: live PR creation not validated against real GitHub (mocked client); branch reuse collisions surface as FAILED records; no auto-merge by design.
- Next step: define/implement M11 continuous maintenance (scheduled scans, regression monitoring) per ROADMAP Phase 5, then release hardening.

## 2026-12-09 - Milestone 11 continuous maintenance (scheduled scans + health trends)

- Date: 2026-12-09
- Milestone: Milestone 11 (continuous maintenance foundation, ROADMAP Phase 5 start)
- Implemented features:
  - Migration `0010_scan_schedules`: per-repository enabled flag + interval (1-720h) + last-scheduled timestamp.
  - Maintenance service (`core/maintenance.py`): schedule get/set, due-scan sweep with QUEUED/RUNNING dedupe, audit events; scan worker sweeps due schedules each loop; manual run-due endpoint for ops/tests.
  - Health trends endpoint: per-scan open/total/severity history from stored summaries, current open-by-severity, delta vs previous scan.
  - API + UI schedule controls and health-trend view in repository detail.
- Tests executed: compileall; node --check; pytest batches (test_maintenance 5 passed incl. due-once semantics, disabled, owner scope, trends; migrations/app/repository batches green).
- Test results: batches green (8 passed + 21 passed, 1 skipped PG in migrations batch).
- Known limitations: polling-based scheduling (worker loop), no CI-failure ingestion or notifications yet (planned next), schedule times based on last scheduled/scan timestamps.
- Next step: M12 notifications + repository maintenance policies; then pipeline-status UX (M13), hardening/observability (M14), release (M15/M16 definitions recorded in ROADMAP updates).

## 2026-12-09 - Milestone 12 notifications and maintenance policies

- Date: 2026-12-09
- Milestone: Milestone 12 (notifications + repository maintenance policies)
- Implemented features:
  - Migration `0011_notifications`: per-repository `maintenance_policies` (min-severity threshold, encrypted webhook URL) and `notifications` (typed events, PENDING/SENT/FAILED/RECORDED).
  - Notification creation hooks: scan completed/failed in store, verification completed, pull request created — opt-in per repository policy with severity threshold filtering.
  - Webhook dispatch with SSRF guards (HTTPS required except localhost dev, no embedded credentials, private/reserved IP literal hosts rejected, no redirects), bounded timeout, failures recorded never raised; scan worker sweeps PENDING notifications.
  - API + UI: policy get/set (URL never returned, host only), notification list/dispatch endpoints, policy controls in repository detail.
- Tests executed: compileall; node --check; pytest batches (notifications+maintenance 12 passed incl. masking, SSRF rejection, threshold filtering, MockTransport dispatch SENT/FAILED; verification+PR 12 passed; migrations upgrade/downgrade pass after inline-unique-constraint fix).
- Test results: batches green (24 passed in final two batches + migrations).
- Known limitations: single threshold (not per-event rules), no email/Slack providers, webhook payload unsigned (URL secrecy is the credential), DNS-rebinding residual risk documented by literal-IP checks only.
- Next step: M13 pipeline-status UX (single lifecycle view per finding), then M14 hardening/observability, M15 deployment packaging, M16 release validation/report.

## 2026-12-09 - Milestone 13 pipeline status

- Date: 2026-12-09
- Milestone: Milestone 13 (pipeline-status UX / lifecycle aggregate)
- Implemented features:
  - `GET /api/repositories/{repo}/findings/{key}/pipeline` (`core/pipeline.py`, registered before the catch-all finding route): per-stage latest/count evidence for finding, investigation, repair plan, candidate patch, verification (incl. passed-patched flag), approval, pull request, plus derived `current_stage` and deterministic `next_actions`.
  - Finding-detail Pipeline status section (auto-loads on finding open, manual refresh).
- Tests executed: compileall; node --check; pytest test_pipeline_status + test_investigations (6 passed, incl. full finding->investigation->plan->patch->verification->approved->pull_request progression and owner-scope 404s).
- Test results: 6 passed in touched batches.
- Known limitations: notification stage is repository-scoped (no finding FK in schema); discarded-patch stage derives from latest patch only.
- Next step: M14 hardening/observability sweep; M15 deployment packaging; M16 final validation + release report.

## 2026-12-09 - Milestone 14 hardening and observability sweep

- Date: 2026-12-09
- Milestone: Milestone 14 (hardening/observability)
- Implemented features:
  - `GET /api/ready`: database + Alembic migration-head readiness checks (503 with typed details when not ready); `/api/health` unchanged.
  - `GET /api/metrics` (authenticated, owner-scoped Prometheus text): repositories, open findings, queued/running/failed scans, verification pass/fail, open PRs, pending notifications.
  - HSTS header on HTTPS requests (existing M4 security headers/request-id middleware retained and verified).
  - Docker verification container user configurable via `PATCHPILOT_VERIFICATION_CONTAINER_USER` (recorded in run environment).
  - Dependabot config for pip + GitHub Actions.
- Tests executed: compileall; node --check (unchanged JS in this slice); pytest test_observability+test_app (21 passed), test_verification (7 passed).
- Test results: batches green.
- Known limitations: metrics require a user token (scrape via authenticated endpoint); readiness reveals migration revision only; container user must match image/copy permissions.
- Next step: M15 deployment packaging (Dockerfile/compose + config docs), then M16 final validation and release report.

## 2026-12-09 - Milestone 15 deployment packaging

- Date: 2026-12-09
- Milestone: Milestone 15 (deployment packaging)
- Implemented features:
  - Hardened Dockerfile: non-root `patchpilot` user, runtime-file-only COPY (no tests/data/secrets), `/api/ready` HEALTHCHECK, data dir ownership.
  - `docker-compose.yml`: persistent data volume, production-safe env defaults, no-new-privileges, healthcheck.
  - Expanded `.env.example` (all PATCHPILOT_* groups, no secrets), hardened `.dockerignore`, Render blueprint env/secret prompts.
  - `docs/DEPLOYMENT.md` (docker/compose/Render, secrets, verification-backend-in-container tradeoff, backups) + README deployment/safety refresh.
- Tests executed: YAML parse (compose/render/dependabot OK); `docker build -t patchpilot:m15 .` exit 0; container smoke: GET /api/ready 200 ready with migrations at head 0011_notifications, POST /api/auth/register 201.
- Test results: image 365MB builds and serves; smoke container removed after checks.
- Known limitations: Docker verification backend inside the app container would require host Docker socket access (deliberately not wired); local-copy backend is trusted-dev only.
- Next step: M16 final validation (full suite in batches, PG migration check, docker verification smoke if image available) + release delivery report.

## 2026-12-09 - Milestone 16 final validation and release report (0.4.0)

- Date: 2026-12-09
- Milestone: Milestone 16 (final validation + release delivery)
- Implemented features:
  - Version alignment: sidebar now v0.4.0 (FastAPI app version was already 0.4.0).
  - `CHANGELOG.md` for 0.4.0 and `docs/RELEASE_REPORT.md` (milestone/CI table, validation matrix, honest live-validation gaps).
  - ROADMAP status updates (Phase 1 credential/test boxes completed by M5 evidence; Phase 3 implemented via M7-M10).
- Tests executed: full local suite in 6 batches across all 23 test files; PostgreSQL migration test against docker postgres:16-alpine; Docker verification backend end-to-end smoke (baseline FAILED -> patched PASSED, source unchanged); compileall; node --check.
- Test results: 159 passed, 1 skipped (PG-only test counted separately: 1 passed on real PostgreSQL); docker smoke all green.
- Known limitations: live GitHub/AI validation not performed (no credentials); see docs/RELEASE_REPORT.md.
- Next step: human review/merge decision on PR #5 by maintainer (agent does not merge `main`).

## 2026-12-20 - 0.5.0 Milestone V5.1 audit + security hardening

- Date: 2026-12-20
- Milestone: Phase A audit + Phase F critical/high fixes (toward 0.5.0 RC)
- Baseline verified: HEAD 82b40f5, clean tree, PR #5 OPEN/unmerged, CI 48294610101 success at HEAD SHA; Docker daemon unavailable; Ollama 0.40.23 + local model present; uv present; no GitHub credentials set.
- Implemented features:
  - docs/AUDIT_0_4_0.md (per-subsystem classification + defects), docs/THREAT_MODEL.md, docs/SECURITY.md, docs/SECURITY_VALIDATION.md.
  - HIGH fix: /api/config (GET/POST), /api/config/test, /api/analyze now require Bearer auth (get_current_user moved before config routes).
  - Registration rate limiting (env-tunable window/cap, audit event) reusing the login limiter store.
  - Request body cap via PATCHPILOT_MAX_REQUEST_BODY_BYTES (default 1 MiB) -> 413 in middleware.
  - Notification webhook DNS-rebinding guard: resolve host, reject non-public addresses, fail closed on resolution errors (bypassed only for injected mock transports in tests).
- Tests executed: compileall; pytest batches (test_app 17, test_security_hardening 4 incl. rebinding, test_notifications, milestone4 hardening, findings/scanner/github/repair/PR/verification batches all green).
- Test results: all touched suites pass; 1 pre-existing PG skip in SQLite runs.
- Known limitations: per-process rate-limit state; Content-Length-only body cap; webhook replay = delivery-id dedupe; live GitHub/AI/Docker validation pending credentials/daemon (documented).
- Next step: Phase B GitHub live-validation guide + expanded mocked coverage; Phase E AI provider registry + Ollama live validation.

## 2026-12-20 - 0.5.0 Milestone V5.2 GitHub live-validation guide + AI provider registry/Ollama live validation

- Date: 2026-12-20
- Milestone: Phase B procedure + Phase E provider registry (toward 0.5.0 RC)
- Implemented features:
  - core/ai_providers.py: presets (ollama/openai/gemini/custom) with requires_key/discovery/local_first metadata + classify_provider; GET /api/config now includes provider info and presets (no secrets).
  - docs/GITHUB_LIVE_VALIDATION.md: complete live procedure for App/OAuth/PAT/webhooks/lifecycle/PR with honest mocked-only status (no GitHub credentials in environment).
  - docs/AI_PROVIDERS.md: provider matrix, roles, grounding/injection posture.
- Tests executed: gated live Ollama suite (PATCHPILOT_LIVE_AI_VALIDATION=true, localhost:11434, local GGUF model) -> 2 passed (discovery+chat), 1 skipped (no paid endpoint configured); default run test_app+test_ai_providers+test_investigations -> 22 passed, 2 skipped.
- Test results: Ollama live-validated locally; OpenAI/Gemini mocked only (keys present but not exercised without spend authorization).
- Known limitations: GitHub live validation pending credentials; provider usage/cost metadata limited to model+latency already returned by analyze/config-test.
- Next step: Phase C/D patch-engine + sandbox maturity (lockfile strategy in isolated env, docker argv hardening review), Phase G benchmarks, Phase J E2E lifecycle test.

## 2026-12-20 - 0.5.0 Milestone V5.3 sandbox argv hardening, E2E lifecycle test, benchmarks

- Date: 2026-12-20
- Milestone: Phase D hardening + Phase G measurements + Phase J E2E (toward 0.5.0 RC)
- Implemented features:
  - Docker argv: ownership label patchpilot.verification=true, --ulimit nofile=256:256, --stop-timeout 5, tmpfs size cap 256m, explicit :rw mount suffix; run environment records docker_version.
  - tests/test_end_to_end.py: full lifecycle (register->scan->finding->investigate->compare->plan->patch->baseline FAIL/patched PASS->approve->PR gate->schedule->policy->trends->notifications->audit->cross-user 404).
  - scripts/benchmark.py + docs/PERFORMANCE.md with measured local numbers (scanner ~0.6-1.6ms median at fixture scale; API reads ~37-40ms in-process).
- Tests executed: pytest test_end_to_end+test_verification+test_candidate_patches (14 passed); benchmark script run.
- Test results: green; Docker daemon unavailable this session so docker-backend runtime re-validation remains pending (argv unit-tested).
- Known limitations: lockfile regeneration intentionally deferred (unsafe without isolated package-manager execution proof); benchmarks are fixture-scale, not load tests.
- Next step: Phase H frontend audit fixes + Phase I topology docs, then 0.5.0 release-candidate assembly (version bump, changelog, RELEASE_REPORT update).

## 2026-12-20 - 0.5.0 release candidate assembly

- Date: 2026-12-20
- Milestone: Phase H auth-state UX + Phase K/I release engineering (0.5.0 RC)
- Implemented features:
  - Frontend: debug-workspace analyze gated on sign-in with auth-gate prompt; refreshConfig distinguishes signed-out vs server-error and surfaces provider label from /api/config.
  - Version alignment: FastAPI version and sidebar both 0.5.0; CHANGELOG 0.5.0 entry (incl. breaking auth behavior note + migration note: no schema change from 0.4.0).
  - docs/RELEASE_REPORT.md updated to 0.5.0 (V5.1-V5.3 + RC rows, current validation matrix, honest gaps).
- Tests executed: compileall; node --check; pytest test_app+security+ai+e2e (23 passed, 2 skipped gated) and verification+PR+notifications (19 passed).
- Test results: green.
- Known limitations: unchanged from V5.3 (live GitHub/paid-AI pending authorization/credentials; Docker daemon re-validation pending).
- Next step: maintainer review of PR #5; do not merge/publish without authorization.

## 2026-12-20 - Production-readiness Milestone P1 (audit + sandbox/patch integrity)

- Date: 2026-12-20
- Baseline re-verified independently: HEAD d5234b0, clean tree, PR #5 OPEN/unmerged, CI 50643265395 success at HEAD SHA; fresh full-suite baseline 165 passed/1 skipped (batches); Docker daemon available this cycle.
- Implemented features:
  - docs/FINAL_ARCHITECTURE_AUDIT.md, docs/PRODUCTION_READINESS.md, docs/KNOWN_LIMITATIONS.md, docs/SECURITY_REVIEW.md (+ SECURITY_VALIDATION P1 section).
  - HIGH fixes: symlink-refusing verification copies (_copy_repo_safely pre/post checks -> BLOCKED); patch SHA-256 re-verification before verification apply (tamper -> BLOCKED); symlinked-manifest skip + oversized-patch refusal in generation; PR patched-contents + apply-check containment.
  - MEDIUM fixes: atomic conditional-UPDATE claims for scans/webhooks; UUID-suffixed materialization temp/backup dirs; bounded chunked-body read in middleware (413).
- Tests executed: full baseline batches (165 passed, 1 skipped); new tests/test_sandbox_hardening.py (tamper PASS deterministic; symlink cases predicate-simulated on this Windows session: 2 passed incl. simulation, 1 honest OS skip); Docker live smoke (baseline FAILED -> patched PASSED, docker_container, source unchanged, no leftover containers); claim probes (first wins, second no-op for scans+webhooks); post-fix batches green.
- Test results: green; symlink OS-level creation unavailable without privilege on this host (never faked).
- Known limitations: MED-4 process-global model config deferred with rationale; per-process rate limits; lockfile regen deferred; live GitHub/paid-AI pending credentials/authorization.
- Next step: Phase F/G/H operations + UX polish docs (SCALABILITY/OPERATIONS), final full-suite + PG/Docker re-validation, release report update.

## 2026-12-20 - Production-readiness Milestone P2 operations/topologies

- Date: 2026-12-20
- Milestone: Phase F/I operations, scalability, and worker topology (toward production-grade 0.5.x)
- Implemented features:
  - docs/SCALABILITY.md (measured fixture-scale numbers, ordered scaling path, explicit non-claims) and docs/OPERATIONS.md (topologies A-D, lifecycle/health, config validation, backup/rollback, troubleshooting).
  - scripts/verification_worker.py: dedicated worker entrypoint (init_db + scan/webhook workers + signal handling) shipped with an honest docstring — execution split is a documented follow-up, not claimed done.
- Tests executed: py_compile + import check for worker entrypoint; docker build patchpilot:p2 (366MB) + container smoke GET /api/ready 200 ready (migrations at 0011 head); prior full batches remain green.
- Test results: green (image rebuilt with P1 changes included).
- Known limitations: verification execution still synchronous in web process (split tracked); no HA/multi-node claims; benchmarks are fixture-scale only.
- Next step: final validation sweep (full suite, PG migration re-check, Ollama gated re-check), RELEASE_REPORT/CHANGELOG refresh, final report.

## 2026-12-20 - Production-readiness final validation sweep (0.5.0)

- Date: 2026-12-20
- Milestone: final full-suite + PostgreSQL + gated Ollama re-validation; RELEASE_REPORT/CHANGELOG refresh
- Implemented features:
  - docs/RELEASE_REPORT.md: P1/P2 milestone rows + final validation matrix (163 passed/1 skipped final sweep; PG 4 passed; Ollama gated 2 passed/1 skipped; Docker backend live-validated).
  - CHANGELOG 0.5.0: sandbox/patch-integrity + atomic-claim + chunked-body entries; testing/docs expansion.
- Tests executed: compileall (app/core/findings/tests/scripts); node --check; pytest batches (54 + 43 + 52 + 14 = 163 passed, 1 skipped honest OS-symlink skip); PostgreSQL smoke (postgres:16-alpine, tests/test_migrations.py 4 passed); gated Ollama (2 passed, 1 skipped paid endpoint).
- Test results: all green; Docker backend previously live-validated this cycle (baseline FAILED -> patched PASSED).
- Known limitations: unchanged (live GitHub/paid-AI pending credentials/authorization; MED-4 process-global config deferred; lockfile regen deferred).
- Next step: maintainer review/merge decision on PR #5 (no merge/publish performed).

## 2026-12-20 - 0.6 Milestone 1: dedicated verification workers

- Date: 2026-12-20
- Checkpoint verified: HEAD 467100b, clean tree, PR #5 OPEN/unmerged, CI 50646324147 success at HEAD.
- Implemented features:
  - Migration `0012_verification_workers`: worker_id, lease_expires_at, heartbeat_at, attempt_count, max_attempts on verification_runs (+indexes).
  - Durable queue: enqueue_verification (validated payload, QUEUED), claim_next_verification (atomic conditional UPDATE lease), heartbeat_verification, recover_stale_verifications (expired lease -> QUEUED or ERROR at max attempts), execute_claimed_verification, drain_verifications, idempotent _finish_run (terminal runs never overwritten).
  - core/verification_worker.py (claim/execute/heartbeat/recover loop, health) started by scripts/verification_worker.py alongside scan/webhook workers; API now queues by default (202, executed:false) with PATCHPILOT_VERIFICATION_QUEUED_DEFAULT opt-out; GET /api/workers/verification/health.
  - Tests: tests/test_verification_queue.py (enqueue-only API, atomic single-winner claim, expired-lease recovery+retry, exhausted attempts -> ERROR, worker execution + idempotent duplicate completion, health auth); existing verification/E2E/sandbox tests converted to queued+drain contract.
- Tests executed: test_verification_queue (6 passed), test_verification (7), test_sandbox_hardening+test_end_to_end (3 passed, 1 skip), test_pull_requests+pipeline+migrations (10 passed, 1 skip). compileall clean.
- Test results: all green.
- Known limitations: single DB-backed queue (no Redis needed; documented), worker execution still bounded by the sandbox backends, no cancellation endpoint yet (timeout + lease recovery cover stuck runs).
- Next step: Milestone 2 per-user AI provider configuration.

## 2026-12-21 - 0.6 Milestone 2: per-user AI provider configuration

- Date: 2026-12-21
- Implemented features:
  - `ai_connections` table/migration `0013_ai_connections` (provider, label, base_url, model, encrypted api key, default flag, last test status).
  - core/ai_config.py: owner-scoped CRUD, masked dicts (no key material), resolve_user_ai_config precedence = own saved connection > env-seeded server default > none (never another user's config), URL validation, key preservation/rotation.
  - /api/config GET/POST, /api/config/test, /api/analyze live mode, and investigation explanation now resolve the authenticated user's config; server `_config` is env-seeded read-only default. New GET /api/ai/connections and DELETE /api/ai/connections/{id} (owner-scoped).
  - Frontend copy updated: encrypted per-account storage instead of memory-only.
  - Tests: tests/test_ai_config.py (cross-tenant isolation incl. analyze 503 for other user, delete denied 404, per-user clear, validation, key preservation/rotation, no key in responses, server-default fallback, test marks status).
- Tests executed: test_ai_config (4) + test_app (17) = 21 passed; investigations/notifications/security (15 passed).
- Test results: green; migr. chain verified 0012 -> 0013 by test_migrations in earlier batch.
- Known limitations: one default connection per user is used for inference (list/delete supported); paid provider calls still require explicit authorization.
- Next step: Milestone 4 distributed rate limiting (DB-backed shared limiter).

## 2026-12-21 - 0.6 Milestone 4: shared (database-backed) rate limiting

- Date: 2026-12-21
- Implemented features:
  - `rate_limit_counters` table/migration `0014_rate_limits`; core/rate_limit.py with atomic fixed-window upserts (SQLite/PostgreSQL), memory backend, and fail-safe fallback to memory (never silently disabled) if the DB backend errors.
  - Existing login/registration limiters now use the shared backend; new per-user limits for live analyze/explanation (30/min default) and connection tests (10/min); per-IP webhook limit (600/min default); active-scan (3) and active-verification (5) queue caps returning 429.
  - docs/RATE_LIMITING.md (backends, table of limits, deployment notes, why Redis is not needed yet).
  - Tests: tests/test_rate_limiting.py (9 passed: DB/memory enforcement, fallback still limits, window rollover, 10-thread concurrency exactly N, scan/verification caps, webhook limit, per-user AI limit with retry guidance).
- Tests executed: test_rate_limiting (9), test_app+security+github+milestone4 (48) green; compile checks.
- Test results: green.
- Known limitations: counters rely on DB availability (documented fallback); Redis deliberately not introduced.
- Next step: Milestone 5 safe lockfile regeneration.

## 2026-12-21 - 0.6 Milestone 5: safe lockfile regeneration

- Date: 2026-12-21
- Implemented features:
  - `lockfile_regenerations` table/migration `0015_lockfile_regenerations`; core/lockfiles.py registry for npm/pnpm/yarn/uv/poetry/pip-tools with fixed allowlisted argv, offline flags, version probes and per-ecosystem lockfile parsers + dependency diffing.
  - Disposable-copy execution (patch SHA re-verified, symlink-safe copy), scrubbed env, timeout, bounded output, network disabled by default (env-gated; API can only narrow), local execution opt-in (PATCHPILOT_ALLOW_LOCAL_LOCKFILE).
  - Unrelated dependency changes -> UNEXPECTED_CHANGES (not approvable); lockfile diff stored with SHA-256; approval/rejection endpoints (owner-scoped, audited).
  - Windows shim resolution fix (npm.CMD) discovered by real-tool test.
  - docs/LOCKFILE_REGENERATION.md with per-ecosystem status (npm TESTED real tool offline via file: dependency; uv PARTIAL; pnpm/yarn/poetry/pip-tools BLOCKED: tool absent here).
  - Tests: tests/test_lockfile_regeneration.py (8 passed: parsers for all six ecosystems, diff/unexpected, generated+approval gate+idempotent decision, unexpected rejection 409, local-opt-in BLOCKED, discarded refused, owner scope, real npm offline regeneration).
- Tests executed: lockfile suite (8), migrations chain via test setup; compile checks.
- Test results: green.
- Known limitations: docker lockfile backend not implemented; approved diff not auto-applied; network resolutions refused by default.
- Next step: Milestone 6 CI failure ingestion + regression monitoring.

## 2026-12-21 - 0.6 Milestone 6: CI failure ingestion and regression monitoring

- Date: 2026-12-21
- Implemented features:
  - `ci_failures` table/migration `0016_ci_failures` (unique run/attempt, owner-scoped via repo link).
  - core/ci_monitoring.py: workflow_run webhook ingestion (failure/timed_out/startup_failure/action_required; success ignored; dedupe), inferred classification from redacted logs, correlation to findings by component mention, bounded+redacted log archive fetch (zip, 5MiB/8k), regression history grouping.
  - Webhook processor handles `workflow_run` without any repository mutation; API endpoints list/get/fetch-logs/regressions (owner-scoped, audited).
  - docs/CI_MONITORING.md with confirmed-vs-inferred semantics and validation status.
  - Tests: tests/test_ci_monitoring.py (5 passed: ingest/dedupe/attempt-distinct/success-ignored/no-mutation/owner-scope, classification+redaction, bounded redacted correlated log attach via MockTransport, HTTP error handling, recurring regression grouping).
- Tests executed: test_ci_monitoring (5); compile checks.
- Test results: green.
- Known limitations: live GitHub log fetch/webhook delivery pending credentials (MOCK-VALIDATED); correlation is a heuristic lead only.
- Next step: Milestone 7 pilot readiness docs/fixtures; Milestone 8 security reassessment docs; Milestone 9 performance; Milestone 10 UX audit; final full validation.

## 2026-12-21 - 0.6 Milestones 7-8: pilot readiness + security reassessment docs

- Date: 2026-12-21
- Implemented features:
  - scripts/create_pilot_repository.py (disposable pilot fixture repo with outdated pin + failing regression test; refuses overwrites) and docs/PILOT_READINESS.md (onboarding, deployment/security checklists, runbook, incident response, feedback process, honest evaluation status).
  - docs/SECURITY_REVIEW_0_6.md, docs/THREAT_MODEL_0_6.md, docs/SECURITY_VALIDATION_0_6.md: full reassessment incl. localStorage token investigation (httpOnly+CSRF migration evaluated and DEFERRED with rationale), pip check clean, per-area evidence table.
  - UX control audit script check: every element ID referenced by app.js exists in index.html (167 referenced, 0 missing); unreferenced IDs are section anchors/ARIA labels only.
- Tests executed: ux id audit (0 missing), pip check (clean); pytest evidence referenced from this cycle's suites.
- Test results: no broken controls; no broken requirements.
- Known limitations: no penetration test; localStorage residual deferred; pilot not yet run with real partners.
- Next step: Milestone 9 performance measurements; final full-suite validation + report.

## 2026-12-21 - 0.6 Milestone 9: performance and reliability measurements

- Date: 2026-12-21
- Implemented features:
  - Re-ran scripts/benchmark.py (scanner 2.87ms small / 5.92ms 200 deps+500-line module; API reads 27-33ms via TestClient) and measured verification-worker throughput (3 queued jobs drained in 1.05s, ~351ms/job, all PASSED, local_copy_subprocess).
  - docs/PERFORMANCE.md 0.6 section with hardware, methodology, and explicit non-claims.
- Tests executed: benchmark script; worker throughput probe; reliability behaviors covered earlier this cycle (lease recovery, exhausted attempts, idempotent completion, atomic claims, stale webhook recovery).
- Test results: measurements recorded; no invented targets.
- Known limitations: fixture-scale, single process, no load generator; not a scalability claim.
- Next step: final full-suite validation in batches + PostgreSQL/Ollama re-checks, then final report.

## 2026-12-21 - 0.6 final validation sweep

- Date: 2026-12-21
- Implemented features:
  - Made test_database_backend_enforces deterministic by freezing the fixed-window clock (a genuine window-boundary flake observed once in a batch run; assertion strength unchanged). Five consecutive file runs green.
  - Final full-suite validation in 7 batches across all 32 test files: 198 passed, 4 skipped (2 gated live-AI, 1 PostgreSQL-only, 1 OS symlink privilege), 0 failed.
- Tests executed: full batches; compile checks; node --check (JS unchanged this batch).
- Test results: green.
- BLOCKED: PostgreSQL re-validation of migrations 0012-0016 - Docker daemon became unavailable mid-session (was available earlier: Docker verification backend live-validated in P1). SQLite Alembic upgrade/downgrade covers the full 0012-0016 chain; PG was validated through 0011 previously.
- Known limitations: see docs/KNOWN_LIMITATIONS.md; live GitHub/paid-AI pending credentials/authorization.
- Next step: final report; maintainer review of PR #5.

## 2026-12-23 - 0.7 Milestone 1: complete verification worker isolation

- Date: 2026-12-23
- Checkpoint verified: HEAD dfa76ae, clean tree, PR #5 OPEN/unmerged, CI 51324075801 green at HEAD, main 3300cbd. Docker daemon unavailable at start; Ollama 0.40.25 present.
- Implemented features:
  - Cancellation: POST /api/repositories/{repo}/verifications/{id}/cancel (owner-scoped) -> QUEUED becomes CANCELLED (audited); RUNNING refused with 409 guidance (lease-held, bounded by timeout/recovery); CANCELLED added to terminal idempotency set.
  - scripts/verification_worker.py is now verification-only (no scan/webhook workers) and documents the trust boundary; docs/VERIFICATION_WORKER_ARCHITECTURE.md added.
  - Tests extended (tests/test_verification_queue.py, 13 passed): API submission without worker, worker execution, lease renewal by owner only, worker crash + lease recovery + restart, duplicate execution/completion, cancellation (queued/refused running), concurrent workers exactly one winner, resource exhaustion BLOCKED, database interruption loop resilience.
- Tests executed: test_verification_queue (13 passed); compileall.
- Test results: green.
- Known limitations: one claim per worker thread; SQLite writer serialization; Docker boundary re-validation pending daemon availability.
- Next step: Milestone 2 secure authentication transport (httpOnly cookie + CSRF).

## 2026-12-23 - 0.7 Milestone 2: secure authentication transport (httpOnly cookie + CSRF)

- Date: 2026-12-23
- Implemented features:
  - Login/register set httpOnly SameSite=Strict session cookie (+ Secure on HTTPS/X-Forwarded-Proto) and a readable double-submit CSRF cookie; get_current_user accepts Bearer (API clients, CSRF-exempt) or cookie.
  - CSRF middleware: cookie-authenticated state-changing requests require X-CSRF-Token matching patchpilot_csrf (constant-time); login/register/oauth callback/webhook exempt. 403 typed error.
  - Logout/logout-all clear cookies and revoke server-side. SPA drops localStorage entirely (legacy token removed on load; bearer API compatibility preserved).
  - docs/AUTHENTICATION_SECURITY.md (transport, lifecycle, migration path, deployment, residuals).
  - Tests: tests/test_auth_transport.py (7 passed) + auth-related regressions; deterministic clock freeze added to fixed-window endpoint tests after observing a boundary flake (assertions unchanged).
- Tests executed: test_auth_transport (7), app/ai_config/security/milestone4/rate_limiting (25 passed), node --check, compileall.
- Test results: green.
- Known limitations: cross-origin SPA mode unsupported without SameSite=None redesign; XSS remains the CSRF/XSS residual (strict CSP).
- Next step: Milestone 4 PostgreSQL revalidation (Docker retry), Milestone 7 CI intelligence tests, Milestone 8 security docs 0.7, pilot/ops docs, final validation.

## 2026-12-23 - 0.7 Milestone 7: CI failure intelligence (evidence levels)

- Date: 2026-12-23
- Implemented features:
  - CIFailure responses now expose derived confidence and evidence levels: failure existence CONFIRMED (GitHub fact), classification MEDIUM/LOW/NONE (inferred from redacted logs), correlation MEDIUM heuristic, root cause HYPOTHESIS only (never confirmed).
  - Tests appended (tests/test_ci_monitoring.py, 10 passed): malformed events ignored, invalid signature 401, truncated 200KB log bounded to 8k, logs endpoint without token 409, correlation accuracy positive+negative with confidence/evidence assertions.
- Tests executed: test_ci_monitoring (10 passed).
- Test results: green.
- Known limitations: correlation remains a heuristic lead; live GitHub logs BLOCKED on credentials.
- Next step: Milestone 8 security reassessment docs 0.7; pilot + production-ops docs; final full validation.

## 2026-12-23 - 0.7 Milestones 3/8/9/10 docs: external validation, security, pilot, operations

- Date: 2026-12-23
- Implemented features:
  - docs/GITHUB_EXTERNAL_VALIDATION.md (BLOCKED live, mocked coverage listed), docs/SECURITY_REVIEW_0_7.md, docs/THREAT_MODEL_0_7.md, docs/SECURITY_VALIDATION_0_7.md.
  - docs/PILOT_PROGRAM.md (fixture matrix, measurements to collect, no invented users), docs/PRODUCTION_DEPLOYMENT.md (topologies, recovery matrix, no HA claim), docs/BACKUP_AND_RESTORE.md (validated restore flow), docs/INCIDENT_RESPONSE.md, docs/UPGRADE_AND_ROLLBACK.md, docs/LOCKFILE_SUPPORT.md (npm TESTED; uv PARTIAL; others BLOCKED).
- Tests executed: documentation-only milestone; referenced suites already executed this cycle (auth 7, queue 13, limits 25, CI 10, AI config 4, verification 7, lockfile 8, sandbox/E2E 3+1 skip). Backup/restore test re-run in final sweep.
- Test results: suites green as recorded.
- Known limitations: GitHub/PostgreSQL/Docker live validation BLOCKED in this environment; paid AI not exercised.
- Next step: final full-suite regression sweep + CI verification + final report.

## 2026-12-24 - 0.8 final qualification: audit, pilot, final security/release docs

- Date: 2026-12-24
- Baseline verified: HEAD e9013f2, clean, PR #5 OPEN/unmerged, main 3300cbd, CI 51337927405 green at SHA, no tags.
- Implemented:
  - FINAL_RELEASE_AUDIT (no open HIGH/CRITICAL; F-1 invalid-constraint gap FIXED with deterministic finding + test; F-2 version metadata aligned to 0.8.0), FINAL_PILOT_REPORT (fixtures RUN: 11 findings, 0 observed false positives, 0.11-0.21s), scripts/run_pilot_fixtures.py (isolated temp DB).
  - FINAL_SECURITY_REVIEW/THREAT_MODEL/SECURITY_VALIDATION, POSTGRESQL_FINAL_VALIDATION (live 0012-0016 BLOCKED: Docker daemon unavailable; static PG DDL verified), GITHUB_FINAL_VALIDATION (BLOCKED: no credentials), LOCKFILE_SUPPORT_FINAL, FINAL_DEPLOYMENT_GUIDE, FINAL_BACKUP_RESTORE_VALIDATION (backup/restore test PASSED), RELEASE_READINESS (gate B LIMITED RELEASE READY), RELEASE_NOTES_DRAFT, UPGRADE_GUIDE, RELEASE_REPORT, KNOWN_LIMITATIONS.
- Tests executed: findings engine (17 incl. new invalid-constraint test), backup restore (1 passed), pilot script (3 fixtures).
- Test results: green.
- Blocked: GitHub live, PostgreSQL 0012-0016 live, Docker sandbox revalidation (daemon down), paid AI.
- Next step: final regression sweep + CI at exact SHA + grand report.

## 2026-12-26 - Final mission Milestone F1: production key fail-safe, XSS tripwire, uv real-tool validation

- Date: 2026-12-26
- Baseline verified: HEAD 1ff8dd1, clean, PR #5 OPEN/unmerged, main 3300cbd, CI 51361418851 green at SHA, migration head 0016; Docker daemon unavailable; GitHub credentials absent; Ollama available.
- Implemented:
  - core/crypto.py: in PATCHPILOT_ENV=production without PATCHPILOT_TOKEN_ENCRYPTION_KEY, refuse to use the dev fallback key (RuntimeError); /api/ready now reports encryption_key missing (503) in production. Dev behavior unchanged.
  - tests/test_frontend_xss_static.py: static innerHTML interpolation tripwire (all dynamic values escaped/numeric/static).
  - uv lockfile ecosystem promoted to TESTED with the real tool: offline path-dependency fixture via the actual regenerate_lockfile path (GENERATED, local-pkg 1.0.0->1.1.0 diff, original lockfile untouched); test tightened to assert GENERATED strictly after it honestly exposed a malformed fixture (BLOCKED refusal worked as designed).
  - docs/LOCKFILE_SUPPORT*.md updated (npm + uv real-tool tested; others BLOCKED).
- Tests executed: test_security_hardening+test_observability+test_frontend_xss_static (11 passed); test_lockfile_regeneration (9 passed).
- Test results: green.
- Known limitations: pnpm/yarn/Poetry/pip-tools tools absent (BLOCKED); Docker/PG/GitHub live validation BLOCKED in this environment.
- Next step: pilot package examples; final regression sweep; handover.

## 2026-12-26 - Final mission Milestone F2/F3: pilot package + full regression + handover

- Date: 2026-12-26
- Implemented: pilot runner now exercises scan -> investigation -> repair plan -> pipeline per fixture (all 201; stage repair_plan; config_review non-actionable with 1 blocker); docs/PILOT_FINAL_PACKAGE.md; docs/PATCHPILOT_FINAL_HANDOVER.md; mission log workstreams closed.
- Tests executed: full sweep across all 35 test files in 6 batches.
- Test results: 223 passed, 4 skipped (2 gated live-AI, 1 PostgreSQL-only, 1 OS symlink privilege), 0 failed.
- Blocked (unchanged): GitHub live, PostgreSQL 0012-0016 live, Docker sandbox revalidation, paid AI, real pilot partners (docs/AUTONOMOUS_FINAL_BLOCKERS.md).
- Release classification: B - Limited Release Ready (docs/PATCHPILOT_FINAL_HANDOVER.md).
