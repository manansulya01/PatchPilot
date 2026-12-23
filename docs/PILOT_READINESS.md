# Pilot Readiness

Checklist for controlled real-world testing with design partners. Nothing
here claims enterprise readiness; it is a pilot gate.

## Fixtures

- `scripts/create_pilot_repository.py` generates a disposable fixture repo
  (outdated pin, buggy rounding module, failing regression test) for
  onboarding and end-to-end demos.

## Onboarding

1. Deploy (see `docs/DEPLOYMENT.md` / `docs/OPERATIONS.md`) with a
   `PATCHPILOT_TOKEN_ENCRYPTION_KEY` and a seeded admin.
2. Create the pilot user, sign in, and open **Repositories**.
3. Add the fixture repository (local path) or connect a throwaway GitHub
   repository (PAT/OAuth/App as available).
4. Run a scan; review findings and evidence.
5. Investigate a finding → compare investigations.
6. Create a repair plan; review blockers.
7. Generate a candidate patch; run baseline and patched verification.
8. Approve only after reviewing verification evidence.
9. Dry-run the pull request, then open it against the throwaway repo.
10. Configure scheduled scans and a notification policy.

## Deployment checklist

- [ ] TLS via reverse proxy; HSTS present on HTTPS.
- [ ] `PATCHPILOT_TOKEN_ENCRYPTION_KEY` set and backed up with the DB.
- [ ] Registration disabled after bootstrap; admin created.
- [ ] Runtime config / live inference policy chosen deliberately.
- [ ] Verification backend chosen (`docker` on host, else runs are BLOCKED).
- [ ] `PATCHPILOT_GITHUB_WEBHOOK_SECRET` set for webhooks.
- [ ] Backup/restore rehearsed (`docs/BACKUP_RECOVERY.md`).
- [ ] Audit retention configured.

## Security checklist

- [ ] No `.env` or keys in the repo (`git status` clean of secrets).
- [ ] Least-privilege GitHub token (read-only unless PRs are being tested).
- [ ] Only trusted repositories for `PATCHPILOT_ALLOW_LOCAL_VERIFICATION`.
- [ ] Per-user AI connections reviewed (`GET /api/ai/connections`).
- [ ] Rate-limit backend `database` when running multiple processes.
- [ ] Webhook endpoint reachable only via HTTPS.

## Operational runbook (pilot)

- **Before pilot day:** `/api/ready` 200, `/api/metrics` reachable with an
  admin token, workers running, Docker verification smoke green.
- **During:** watch `patchpilot_scans_failed`, `patchpilot_verifications_failed`,
  notification webhook errors, and `github.webhook.*` audit events.
- **Incident response:** if a scan/verification misbehaves, stop the worker
  (`PATCHPILOT_DISABLE_SCAN_WORKER=true` redeploy), preserve the DB and logs,
  discard affected candidate patches (rollback endpoint), rotate any exposed
  token, and record the incident with the audit trail.
- **Backup/restore:** copy DB + encryption key; restore into a fresh
  deployment and verify `/api/ready` and one login before resuming.
- **Troubleshooting:** see `docs/OPERATIONS.md`; verification `BLOCKED`
  always states the reason.

## Feedback collection

- Ask partners to record: task attempted, outcome (done/blocked), evidence
  they trusted or distrusted, and minutes saved or lost per task.
- Collect `/api/audit` exports (owner-scoped) and verification run IDs with
  each report; never collect secrets or private source without consent.
- Weekly review: triage feedback into bugs / missing evidence / UX / docs.

## Evaluation status

Fresh-install Docker smoke and the full lifecycle are validated locally
(see RELEASE_REPORT); multi-user and real-partner feedback are not yet
evaluated. Do not describe PatchPilot as enterprise-ready before that.
