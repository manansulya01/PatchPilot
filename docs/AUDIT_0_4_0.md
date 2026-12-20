# PatchPilot 0.4.0 Audit (Phase A, 2026-12-20)

Baseline verified before changes: branch `product/autonomous-maintenance-engine`,
HEAD `82b40f591cdff9b5dcce155e1beeabc6cf0b8eaf`, clean tree, PR #5 OPEN/unmerged
(head matches HEAD), latest CI run `48294610101` success at that SHA, no local tags.

Classification legend: **L** implemented+locally tested, **C** CI tested,
**M** mocked-integration tested, **V** live-service validated,
**P** partial, **N** not implemented, **K** known limitation.

| Subsystem | Class | Notes / gaps found |
|---|---|---|
| Repository intelligence + inventory | L+C | Read-only scanner, manifest/lockfile parsing; broader ecosystem depth is a roadmap item. |
| Findings engine (+OSV) | L+C | Deterministic, versioned schema; Dependabot ingestion not implemented. |
| DB models/migrations 0001–0011 | L+C, PG-validated in 0.4.0 | SQLite default; PostgreSQL validated in 0.4.0 cycle. |
| Authentication/authorization | L+C; **fixed in 0.5.0** | `/api/config*` and `/api/analyze` were unauthenticated (HIGH). Now require Bearer auth. Login rate-limited; registration now rate-limited too. |
| User isolation | L+C | Owner-scoped reads verified in tests; scan GET checks repo ownership. |
| GitHub App/PAT/OAuth | M (live pending) | JWT/install-token/OAuth implemented; no live credentials available. |
| Repo sync/materialization | M+L | file:// materialization tested; https askpass unit-tested, never live-cloned. |
| Webhook processing | M+L | Signature/dedupe/retry/dead-letter/stale tested with fixtures; no live delivery. Replay relies on GitHub delivery-id dedupe (no timestamp window). |
| Investigations + comparison | L+C | Deterministic evidence; AI explanation faked in tests. |
| AI explanation grounding | M | OpenAI-compatible path with untrusted-data framing; live provider pending. |
| Repair planning | L+C | Deterministic; ambiguous findings stay manual-review. |
| Patch generation | L+C, **P** | Dependency-manifest bumps only; no lockfile regeneration (Phase C). |
| Patch validation/rollback | L+C | patch_guard + `git apply --check`; rollback = discard (source never modified). |
| Isolated verification | L+C (local backend), Docker validated in 0.4.0 | Docker daemon unavailable in this environment now; engine/backend selection re-verified by tests. |
| Pull request automation | M | Fake client covers call order/content; no live PR created. |
| Scheduling/health trends | L+C | Polling sweep in scan worker; no external scheduler. |
| Notifications | L+C; **hardened in 0.5.0** | DNS-rebinding gap: hostname-only validation. Now resolves and rejects non-public addresses on real dispatch. |
| Metrics/health | L+C | Owner-scoped metrics; readiness checks DB + migration head. |
| Docker/Compose/Render | L (0.4.0 build) | Packaging unchanged this milestone. |

## Defects fixed in Milestone V5.1

1. **HIGH — unauthenticated model config/analysis endpoints.** `GET/POST /api/config`,
   `POST /api/config/test`, and `POST /api/analyze` required no credentials: anyone
   could repoint the server's model endpoint, burn quota, or read config topology.
   All four now require `Depends(get_current_user)`. Existing tests updated to
   authenticate (Behavior note: the unauthenticated debug workspace no longer works
   without signing in — consistent with the rest of the product).
2. **MEDIUM — no registration rate limit.** Registration now uses the same
   in-process limiter family with its own env-tunable window/cap and audits
   `auth.register.rate_limited`.
3. **MEDIUM — no request-body size bound.** New `PATCHPILOT_MAX_REQUEST_BODY_BYTES`
   (default 1 MiB) enforced in middleware via `Content-Length` → 413.
4. **MEDIUM — DNS rebinding on notification webhooks.** Dispatch now resolves the
   hostname and rejects private/reserved/multicast/loopback/unspecified results
   (fail-closed on resolution errors). Mock transports used by tests bypass
   resolution by design; production dispatch always resolves.

## Residual known issues (tracked, see SECURITY.md)

- In-memory rate limits are per-process (documented; multi-worker deployments
  should front with a proxy limiter).
- `Content-Length`-only body limiting (chunked bodies rely on framework limits).
- Webhook replay protection = delivery-id dedupe only.
- Live GitHub/AI validation pending credentials (Phase B/E procedures added).
- Docker daemon unavailable during this audit session; sandbox re-validation
  pending daemon availability (engine tests remain green on the local backend).
