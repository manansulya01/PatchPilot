# Final Security Validation (0.8)

Evidence from executed tests. Labels: PASS (executed), BLOCKED, DEFERRED.

| Control | Evidence (suite) | Result |
|---|---|---|
| Auth required on config/analyze | test_security_hardening | PASS |
| Cookie attributes, CSRF enforcement, Bearer exemption, logout revocation, expiry, Secure behind proxy, tenant isolation | test_auth_transport (7) | PASS |
| Worker isolation: claim/recovery/restart/duplicates/cancel/concurrency/resource/DB-interruption | test_verification_queue (13) | PASS |
| Shared limiter concurrency/window/fallback/caps | test_rate_limiting + milestone4 hardening (25) | PASS |
| Sandbox refusals, timeouts, docker argv, env scrubbing | test_verification (7), test_sandbox_hardening (2 pass, 1 skip OS privilege) | PASS |
| Patch tamper → BLOCKED | test_sandbox_hardening | PASS |
| Lockfile trust boundary + real npm offline | test_lockfile_regeneration (8) | PASS |
| CI ingestion/redaction/correlation/dedupe/owner scope | test_ci_monitoring (10) | PASS |
| Unknown-constraint finding | test_findings_engine | PASS |
| Per-user AI isolation | test_ai_config (4) | PASS |
| Backup/restore | test_backup_restore | PASS |
| Full lifecycle E2E | test_end_to_end | PASS |
| Docker sandbox live | Daemon unavailable this session | BLOCKED |
| GitHub live | No credentials | BLOCKED |
| Paid AI providers live | No spend authorization (Ollama local validated earlier) | BLOCKED |
| PostgreSQL live 0012–0016 | Daemon unavailable | BLOCKED |
| Professional penetration test | Not performed | BLOCKED (not claimed) |

No test was removed or weakened; one fixed-window test was made deterministic
by freezing the clock (assertions unchanged).
