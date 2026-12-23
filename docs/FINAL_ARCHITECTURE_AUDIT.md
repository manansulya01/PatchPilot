# Final Architecture Audit — PatchPilot 0.5.0 baseline (2026-12-20)

Baseline verified independently: HEAD `d5234b0`, clean tree, PR #5 OPEN
(head == HEAD), CI `50643265395` success at that SHA, no tags. Fresh local
baseline re-run: **165 passed, 1 skipped** across all suites (batches),
plus compile + `node --check` clean. Docker daemon **available** this
session (29.10.1); Ollama 0.40.23 + local model available; `uv` present;
no GitHub credentials configured; paid-provider keys present but not
exercised (no spend authorization).

## Subsystem classifications

Implemented/Tested/Live labels follow the §16 taxonomy.

| Subsystem | Status | Evidence / gaps |
|---|---|---|
| Repository intelligence, inventory, findings (+OSV) | IMPLEMENTED + TESTED | Read-only scanner; broader ecosystem depth remains a roadmap item |
| Persistence (SQLite/PG, migrations 0001–0011) | IMPLEMENTED + TESTED; PG LIVE-VALIDATED (0.4.0) | Singleton engine quirks noted below |
| AuthN/AuthZ + tenant isolation | IMPLEMENTED + TESTED | Bearer sessions (hashed, revocable, TTL), PBKDF2; owner checks on repo-scoped routes. **Config-global state is process-wide (see HIGH-1 disposition)** |
| GitHub App/OAuth/PAT, sync, materialize | IMPLEMENTED + MOCK-VALIDATED | No live credentials; procedure in GITHUB_LIVE_VALIDATION.md |
| Webhooks (sign/dedupe/retry/dead-letter) | IMPLEMENTED + TESTED (fixtures) | Replay = delivery-id dedupe; no timestamp window |
| Investigations + comparison + AI explanation | IMPLEMENTED + TESTED (deterministic); AI path MOCK-VALIDATED, Ollama LIVE-VALIDATED | Grounded payloads; demo/local separation preserved |
| Repair planning | IMPLEMENTED + TESTED | Deterministic; ambiguous → manual_review + blockers |
| Patch generation/validation/rollback | IMPLEMENTED + TESTED | Manifest bumps only; lockfile regen DEFERRED (see below) |
| Isolated verification (Docker/local backends) | IMPLEMENTED + TESTED; Docker LIVE-VALIDATED this cycle | Baseline FAILED → patched PASSED in real containers; see SECURITY_REVIEW |
| Approvals + PR automation | IMPLEMENTED + MOCK-VALIDATED | Gates enforced; live PR blocked on credentials |
| Scheduling/health trends | IMPLEMENTED + TESTED | Polling sweep; worker interruption recovery exists |
| Notifications + policies | IMPLEMENTED + TESTED | SSRF/DNS-rebinding hardened (0.5.0 + this cycle) |
| Pipeline status | IMPLEMENTED + TESTED | Derived stages; notifications repo-scoped only |
| Observability (health/ready/metrics) | IMPLEMENTED + TESTED | Owner-scoped metrics |
| Docker/Compose/Render | IMPLEMENTED + TESTED (0.4.0 build/smoke) | Socket-into-container deliberately unwired |
| Frontend workflows | IMPLEMENTED + TESTED (syntax); auth-gated workspace fixed 0.5.0 | No fake controls found; remaining UX polish in PRODUCTION_READINESS |

## Issues found this audit (classified)

### CRITICAL
- None open at baseline. (The 0.5.0 HIGH — unauthenticated config/analyze —
  was fixed in V5.1 and re-verified this cycle.)

### HIGH
- **HIGH-1 (fixed this cycle, Milestone P1): verification/patch integrity.**
  (a) `shutil.copytree(symlinks=False)` silently dereferenced symlinks,
  pulling out-of-repo content into verification/PR copies.
  (b) Verification never re-checked stored `patch_text` against the recorded
  SHA-256, so a tampered patch body would be applied and could earn a PASS.
  Fixes: `_copy_repo_safely` (pre/post symlink + escape refusal → BLOCKED),
  SHA-256 re-verification before execution, symlink/size guards in patch
  generation, oversized-patch refusal, PR patched-contents symlink refusal,
  apply-check temp-root containment. Regression tests in
  `tests/test_sandbox_hardening.py` (tamper path passes deterministically;
  symlink path tested via predicate simulation where the OS denies link
  creation — honestly skipped, never faked).

### MEDIUM
- **MED-1 (fixed P1): non-atomic job claims.** Scan/webhook claims were
  SELECT-then-write; concurrent workers could double-process. Now
  conditional-UPDATE claims (`status='QUEUED'/'received|failed_retry' AND due`)
  with rowcount arbitration — verified sequentially (first wins, second no-op).
- **MED-2 (fixed P1): fixed `.tmp`/`.bak` workspace names** in materialization
  allowed cross-request clobbering. Now per-call UUID-suffixed temp/backup dirs.
- **MED-3 (fixed P1): chunked request bodies bypassed the size cap.**
  Content-Length-less POST/PUT/PATCH bodies are now read and bounded (413).
- **MED-4 (documented, deferred): process-global model connection.**
  `_config` is shared across users by design (single-operator local-first
  model from 0.1.0). Any authenticated user can repoint/test the endpoint.
  Mitigation today: auth required (V5.1). Proper fix = per-user connection
  records or admin-only config — deferred to post-RC with rationale in
  PRODUCTION_READINESS; not silently changed mid-RC.
- **MED-5 (documented): singleton engine/factory** in `core/db.py` keyed by
  URL string; multi-database embeddings/tests must reset state (existing
  pattern). No user-data risk in supported single-DB deployment.
- **MED-6 (documented): per-process in-memory rate limiting** (login/register).
  Correct for single-process deployments; multi-worker needs a shared store.
- **MED-7 (documented): timing** — `authenticate_user` returns early for
  unknown/inactive emails (no dummy hash). Account-enumeration via timing is
  low-risk here (generic 401, login limiter), noted for completeness.

### LOW
- Webhook replay protection relies on delivery-id dedupe only (no timestamp window).
- `Content-Length` cap now complemented by chunked-body bound; other framework
  parsers rely on downstream limits.
- Frontend relies on `localStorage` bearer tokens (XSS-adjacent residual;
  CSP `script-src 'self'` mitigates).
- `init_db` falls back to `create_all` on migration errors (legacy compat) —
  readiness endpoint surfaces migration drift, mitigating silent staleness.

### INFORMATIONAL
- Dead-code candidates reviewed (e.g., legacy demo workspace retained by
  design); no fake/placeholder controls found in production views.
- Lockfile regeneration (npm/pnpm/yarn/uv/Poetry/pip-tools): **DEFERRED with
  justification** — safe generation requires pinned package-manager versions
  inside the isolated environment plus diff/consistency validation; shipping
  a blind implementation would violate the trust model. Manifest bumps +
  verification remain the supported repair path today.

## What was re-validated live this cycle

- Docker backend: image build + baseline FAILED → patched PASSED in real
  network-none containers, zero leftover containers, source untouched.
- Ollama: discovery + chat JSON (gated suite, local model).
- Claim atomicity: sequential double-claim checks for scans and webhooks.
