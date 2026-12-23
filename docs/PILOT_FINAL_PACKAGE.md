# Pilot Final Package

Status: **PREPARED + RUN on reproducible fixtures.** No real customer pilot
has occurred; no partners, testimonials, or adoption numbers are claimed.

## What a developer gets

- **Quick start:** `docs/FINAL_DEPLOYMENT_GUIDE.md` (install, bootstrap admin,
  disable registration, start the verification worker).
- **Fixture generator:** `scripts/create_pilot_repository.py` (small safe repo
  with an outdated pin and a failing regression test).
- **Pilot runner:** `scripts/run_pilot_fixtures.py` (Python/Node/mixed fixtures
  through the real API in an isolated temp DB).
- **Supporting docs:** `docs/PILOT_READINESS.md` (checklists/runbook),
  `docs/PILOT_PROGRAM.md` (partner process), `docs/KNOWN_LIMITATIONS.md`,
  `docs/SECURITY.md`, `docs/VERIFICATION.md`.

## Supported repository requirements

Python and Node manifests/lockfiles the scanner supports; read-only access to
a local path or a GitHub repo; no symlinks escaping the repository (refused);
bounded size (scanner limits; verification copy limit 5000 files / 200 MiB).

## Security & privacy

Repository code is never executed in the web process. Verification runs
allowlisted checks in disposable copies (Docker network-none preferred;
local-copy only with explicit opt-in for trusted repos). AI is optional and
per-user; secrets are encrypted at rest and never returned. Data stays in the
deployment DB; nothing is sent to third parties unless you configure a
provider or GitHub.

## Data retention

Audit events pruned per `PATCHPILOT_AUDIT_RETENTION_DAYS` (default 90);
scans/findings/investigations/patches persist until the repository is deleted
or the DB is pruned. Backups are operator-controlled.

## Measured fixture results (2026-12-26, this host)

| Fixture | Findings | Categories | Scan time | Investigation | Repair plan | Pipeline stage |
|---|---|---|---|---|---|---|
| Python | 3 | INVALID_CONSTRAINT, MISSING_LOCKFILE, CI_CONFIG_ISSUE | 0.19 s | 201 (1 fact, 1 unknown) | config_review, 1 blocker, non-actionable | repair_plan |
| Node | 2 | MALFORMED_LOCKFILE, CI_CONFIG_ISSUE | 0.10 s | 201 (1 fact, 1 unknown) | config_review, 1 blocker | repair_plan |
| Mixed | 6 | MALFORMED_CONFIG, MISSING_LOCKFILE ×2, BROKEN_TEST_CONFIG ×2, CI_CONFIG_ISSUE | 0.10 s | 201 (1 fact, 1 unknown) | config_review, 1 blocker | repair_plan |

- False positives observed: 0 of 11 (each finding maps to a planted condition).
- Missed issues: 0 known after the invalid-constraint fix (0.8).
- Plans are correctly non-actionable for config/CI findings (no invented patch).
- Patch → verification examples for dependency findings: `tests/test_end_to_end.py`
  (baseline FAILED → patched PASSED on a disposable copy).

Resource use is bounded by scanner limits; verification is bounded by
timeout/copy limits. Real-world precision on third-party code is **not yet
measured**.

## Feedback template

Task attempted · outcome (done/blocked) · evidence trusted/distrusted ·
minutes saved/lost · environment · attach verification run IDs and audit
export (never secrets).

## Reproduce

```powershell
.\.venv\Scripts\python.exe scripts\run_pilot_fixtures.py
```

It uses a temporary database and synchronous scan mode; your data directory
is untouched.
