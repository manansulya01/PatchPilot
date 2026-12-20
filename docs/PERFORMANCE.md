# Performance Measurements

Measured locally with `python scripts/benchmark.py` (in-process scanner + TestClient).
Re-run on your hardware before drawing capacity conclusions; these numbers do not transfer automatically.

| Operation | Median (ms) | Samples (ms) |
|---|---|---|
| scan_repository small (2 deps) | 0.63 | [1.67, 0.63, 0.51] |
| scan_repository 200 deps + 500-line module | 1.56 | [19.63, 1.56, 1.32] |
| GET dashboard (1 repo) | 37.58 | [49.45, 36.89, 37.58] |
| GET findings limit=200 | 40.44 | [47.41, 40.44, 38.46] |
| GET health-trends | 36.46 | [40.71, 36.16, 36.46] |

## Notes

- Scans run in the durable DB-backed worker; `scan_repository` above measures the read-only inventory pass only.
- Verification jobs are bounded by `PATCHPILOT_VERIFICATION_TIMEOUT_SECONDS` and copy limits (5000 files / 200 MiB).
- Indexes: findings (repo,status/severity/category), investigations/plans/patches/verifications/approvals/PRs (repo,finding/patch), notifications (repo,created), scans (repo,status started).
