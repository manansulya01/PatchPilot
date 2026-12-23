# Incident Response

## Severity

- **SEV1**: suspected secret/token exposure, cross-tenant data access, or
  arbitrary code execution outside the sandbox.
- **SEV2**: verification results wrong or forged, webhook abuse, denial of
  service, data loss.
- **SEV3**: degraded feature, failed integration, worker backlog.

## Immediate steps (SEV1/SEV2)

1. **Contain**: stop accepting traffic / workers (`PATCHPILOT_DISABLE_*`,
   scale down, or stop the processes). Do not delete evidence.
2. **Preserve**: copy the DB, server logs, and audit exports before changes.
3. **Rotate**: invalidate sessions (`logout-all` or DB-level revoke), rotate
   GitHub tokens/installations, AI provider keys, webhook secret, and the
   encryption key only if it may be compromised (re-encryption required).
4. **Assess**: identify affected tenants via audit events
   (`github.*`, `auth.*`, `verification.*`, `lockfile.*`, `ci_failure.*`).
5. **Recover**: restore a known-good backup if integrity is in doubt
   (`docs/BACKUP_AND_RESTORE.md`), redeploy a verified commit, verify
   `/api/ready`.
6. **Notify**: inform affected users/partners with facts only.
7. **Post-mortem**: timeline, root cause, detection gap, corrective commits
   with tests.

## Evidence sources

- `/api/audit` (owner-scoped; admin sees all)
- Verification/CI records (`patch_sha256`, hashes, statuses)
- Webhook delivery records and lease/worker fields
- Server logs (request IDs)

## Do not

- Do not claim a breach or a fix before evidence exists.
- Do not merge or publish anything during containment.
- Do not delete logs or the DB to "clean up".

## Communication template

> Incident: <id> · Severity: <sev> · Status: investigating/mitigated/resolved
> Impact: <systems/tenants> · Evidence: <what is known> · Next update: <time>
