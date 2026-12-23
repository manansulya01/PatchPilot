# Release Readiness (0.8)

## Version decision

`0.8.0`: since 0.5.0 the product gained cookie auth, a separated verification
worker, per-user AI configuration, shared rate limiting, lockfile
regeneration, CI intelligence, and pilot tooling. These are substantive
feature/behavior changes; 0.8.0 matches the delivered cycles. No tag or
release was created.

## Gate matrix

| Requirement | Status | Evidence |
|---|---|---|
| Full repository audit | DONE | `docs/FINAL_RELEASE_AUDIT.md` |
| Critical/high issues resolved | DONE (none open) | Audit F-1/F-2 fixed; F-3/F-4 blocked infra |
| PostgreSQL migrations 0001–0016 | PARTIAL / **BLOCKED** (live 0012–0016) | `docs/POSTGRESQL_FINAL_VALIDATION.md` |
| GitHub live integration | **BLOCKED** | `docs/GITHUB_FINAL_VALIDATION.md` |
| Docker sandbox live | **BLOCKED** this session (validated in earlier cycles) | `docs/FINAL_SECURITY_VALIDATION.md` |
| Verification isolation | DONE (tested; worker separated) | `test_verification_queue.py` |
| Auth transport hardened | DONE | `test_auth_transport.py`, `docs/AUTHENTICATION_SECURITY.md` |
| Tenant isolation | PASS | multiple suites |
| Shared rate limiting | PASS | `test_rate_limiting.py` |
| Lockfile support classified | DONE | `docs/LOCKFILE_SUPPORT_FINAL.md` |
| Patch integrity | PASS | tamper tests |
| CI monitoring evidence-driven | DONE | `test_ci_monitoring.py` |
| Backup/restore validated | SQLite PASS; PG documented | `docs/FINAL_BACKUP_RESTORE_VALIDATION.md` |
| Full lifecycle E2E | PASS | `test_end_to_end.py` |
| All suites green | YES (final sweep) | see release report |
| Docs match implementation | YES with blocked items labelled | this file |
| Clean tree / pushed / CI at final SHA | YES at completion | final report |

## Release gate classification

**B. LIMITED RELEASE READY** — suitable for controlled single-operator or
small-team deployments with documented limitations. Not general availability
(blocked live GitHub, PostgreSQL newest migrations, Docker re-validation this
session) and not enterprise ready (no independent security assessment, no HA,
no SSO/RBAC beyond admin/user).

## Recommendation

Keep PR #5 open for owner review; merge only after the owner accepts the
blocked-validation gaps or runs them with credentials/infrastructure. Then
tag/publish only with explicit authorization.
