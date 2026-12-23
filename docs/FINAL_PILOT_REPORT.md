# Final Pilot Report

Status: **PREPARED + RUN on local fixtures**. **No real pilot partners, users,
or testimonials exist**; nothing here is presented as partner feedback.

## What was run (2026-12-24)

`scripts/run_pilot_fixtures.py` creates three disposable repositories in an
isolated temp DB and drives the real API (register → repository → scan →
findings). Measured output:

| Fixture | Planted problems | Findings | Categories | Scan time |
|---|---|---|---|---|
| Python | invalid pin syntax, no lockfile, no CI | 3 | INVALID_CONSTRAINT, MISSING_LOCKFILE, CI_CONFIG_ISSUE | 0.21 s |
| Node | malformed package-lock, no CI | 2 | MALFORMED_LOCKFILE, CI_CONFIG_ISSUE | 0.11 s |
| Mixed | malformed pyproject, missing py+node locks, no test config, no CI | 6 | MALFORMED_CONFIG, MISSING_LOCKFILE ×2, BROKEN_TEST_CONFIG ×2, CI_CONFIG_ISSUE | 0.12 s |

- **False positives observed:** 0 of 11 reported findings (each maps to a
  planted condition).
- **Recall gap found and fixed:** the Python invalid constraint was initially
  not flagged → new deterministic `INVALID_CONSTRAINT` finding with a
  regression test (`tests/test_findings_engine.py`).
- Deterministic: identical inputs produce stable finding IDs (tested).

## What was NOT run

- Real third-party repositories and real maintainers (no partners authorized
  or available).
- Node/Yarn/pnpm workspace scans beyond the single fixture.
- Patch → verification → PR on the pilot fixtures with live GitHub (BLOCKED:
  no credentials).

## Reproducing

```powershell
.\.venv\Scripts\python.exe scripts\run_pilot_fixtures.py
```

Uses a temporary DB and synchronous scan mode; it never touches your data
directory.

## Measurements still to collect with partners

Finding precision on real code, investigation usefulness ratings, patch
correctness, verification accuracy, UX friction, and resource consumption
(see `docs/PILOT_PROGRAM.md`). None are estimated here.
