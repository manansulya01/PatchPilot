# Security Review (2026-12-20)

Scope: full codebase re-audit at 0.5.0 (`d5234b0`). Method: code inspection
of every route/store boundary plus regression tests. **No penetration test
was performed; none is claimed.**

## Fixed this cycle (Milestone P1)

| ID | Sev | Issue | Fix | Regression test |
|---|---|---|---|---|
| P1-1 | HIGH | Verification/PR copies dereferenced symlinks (`copytree(symlinks=False)`), pulling out-of-repo content into disposable workspaces | `_copy_repo_safely`: pre/post symlink + escape refusal → `BLOCKED`; PR patched-contents + apply-check containment; patch generation skips symlinked manifests and refuses oversized patches | `tests/test_sandbox_hardening.py` (tamper deterministic PASS; symlink path via predicate simulation where OS denies link creation — 1 honest skip) |
| P1-2 | HIGH | Patch SHA-256 recorded but never re-verified before verification apply | Recompute SHA-256 of stored `patch_text` at verification start; mismatch → `BLOCKED` | `test_verification_refuses_tampered_patch_text` |
| P1-3 | MED | Non-atomic scan/webhook claims (SELECT-then-write race) | Conditional-UPDATE claims with rowcount arbitration | Sequential double-claim probe (first wins, second no-op) + existing suites |
| P1-4 | MED | Fixed `.tmp/.bak` workspace names in materialization | UUID-suffixed per-call temp/backup dirs | Existing materialize tests green |
| P1-5 | MED | Chunked request bodies bypassed size cap | Bounded body read for Content-Length-less mutating requests → 413 | Existing security suite green (see SECURITY_VALIDATION) |

## Previously fixed (0.5.0 V5.1, re-verified)

Unauthenticated `/api/config*` + `/api/analyze` (HIGH) → Bearer auth.
Registration rate limiting. Body cap via Content-Length. Notification
webhook DNS-rebinding guard (resolve + reject non-public, fail-closed).

## Verified sound (no change)

- Passwords: PBKDF2-SHA256, 200k iterations, 16-byte salt; sessions hashed
  (SHA-256), revocable, TTL-bounded; logout-all revokes all.
- Authorization: repo-scoped owner checks on findings/scans/investigations/
  plans/patches/approvals/PRs/notifications; metrics owner-scoped; audit
  list restricted (admin all / user own).
- Injection: ORM parameter binding throughout; no string-built SQL found;
  subprocess calls use argv lists (no shell), allowlisted verification
  commands only; child env scrubbed to an allowlist.
- Secrets: encrypted at rest; askpass carries no secret on disk; token
  redaction in clone errors; API never returns keys/tokens.
- Headers/CORS: security headers + CSP `self`, HSTS on HTTPS, CORS only when
  origins configured (credentials allowed origin list).
- Uploads/paths: workspace containment checks, credentialed clone URLs
  rejected, patch path-traversal guard.

## Residual risks (accepted/documented)

Per-process rate limits; process-global model config (MED-4);
`localStorage` bearer tokens; webhook replay = dedupe only; auth timing
skew on unknown emails; dev fallback key file when env key unset.
See `docs/KNOWN_LIMITATIONS.md` and `docs/THREAT_MODEL.md`.
