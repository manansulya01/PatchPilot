# Performance Measurements

Measured locally with `python scripts/benchmark.py` (in-process scanner + TestClient).
Re-run on your hardware before drawing capacity conclusions; these numbers do not transfer automatically.

| Operation | Median (ms) | Samples (ms) |
|---|---|---|
| scan_repository small (2 deps) | 2.87 | [20.08, 2.87, 2.73] |
| scan_repository 200 deps + 500-line module | 5.92 | [18.74, 5.9, 5.92] |
| GET dashboard (1 repo) | 33.31 | [46.07, 32.52, 33.31] |
| GET findings limit=200 | 31.33 | [36.43, 31.33, 23.18] |
| GET health-trends | 27.04 | [31.94, 27.04, 26.69] |

## Notes

- Scans run in the durable DB-backed worker; `scan_repository` above measures the read-only inventory pass only.
- Verification jobs are bounded by `PATCHPILOT_VERIFICATION_TIMEOUT_SECONDS` and copy limits (5000 files / 200 MiB).
- Indexes: findings (repo,status/severity/category), investigations/plans/patches/verifications/approvals/PRs (repo,finding/patch), notifications (repo,created), scans (repo,status started).

## 0.6 re-measurement (2026-12-21)

Hardware/OS: this development host (Windows, Docker 29.10.1, Python 3.13 venv).
Method: `python scripts/benchmark.py` (in-process scanner + TestClient, 3 samples,
median) and a verification-worker throughput probe (enqueue 3 `python_compile`
runs for a 100-line repo, then `VerificationWorker.drain()`; local-copy backend).

| Operation | Median |
|---|---|
| scan_repository small (2 deps) | 2.87 ms |
| scan_repository 200 deps + 500-line module | 5.92 ms |
| GET dashboard (1 repo) | 33.31 ms |
| GET findings limit=200 | 31.33 ms |
| GET health-trends | 27.04 ms |

Verification worker: 3 queued jobs drained in 1.05 s (**~351 ms/job**, all
PASSED, `local_copy_subprocess`; includes repo copy + claim + execute + lease
finalization).

Limitations: fixture-scale only, single process, no load generator; API numbers
include TestClient overhead. These are not capacity or scalability claims.
