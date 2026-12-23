# Pilot Program

Controlled testing with real maintainers. No pilot users or testimonials are
claimed until they actually exist.

## Environment

1. Deploy per `docs/PRODUCTION_DEPLOYMENT.md` (TLS proxy, encryption key,
   admin bootstrap, workers + verification worker).
2. Create the pilot user and sign in.
3. Onboard repositories with the fixture generator
   (`scripts/create_pilot_repository.py`) and real partner repos.

## Workflow under test

Register → sign in → (optional) configure AI provider → connect repo → scan →
review findings/evidence → investigate → compare → repair plan → candidate
patch → inspect diff → baseline verification → patched verification →
approve → dry-run PR → open PR → schedule scans/monitoring.

## Repository matrix (local fixtures)

| Type | Fixture | Focus |
|---|---|---|
| Small Python | pilot fixture (2 deps, 1 failing test) | full lifecycle speed |
| Medium Python | this repository itself (read-only scan) | scanner breadth |
| Node.js | package.json + package-lock fixture | npm lockfile + findings |
| Mixed language | Python + Node manifests | inventory union |
| Dependency problems | outdated pins | findings/repair |
| Config problems | malformed pyproject/package.json | unknown handling |
| Broken tests | failing suite | baseline FAIL → patched PASS |

## Measurements to collect (not invented)

- Scan reliability: completed/failed/truncated counts per repo.
- Finding precision: sampled findings judged true/false positive by the partner.
- Investigation usefulness: partner 1–5 rating + whether they read evidence.
- Patch correctness: verification outcome and post-merge regression.
- UX friction: minutes per task, blocked steps.
- Resources: scan seconds, verification seconds, peak RSS.

All numbers go into a pilot log; none are estimated in advance.

## Partner tasks

- Pick 2–3 real maintenance chores; attempt each with PatchPilot.
- Review every patch (PatchPilot never merges).
- Report: task, outcome, evidence trusted/distrusted, time saved/lost.
- Export audit history (owner-scoped) with each report; never share secrets.

## Exit criteria

- 3 partners complete at least one full lifecycle on non-critical repos.
- Zero unreviewed PRs created; zero cross-tenant incidents.
- Critical bugs triaged within the agreed window.
- A written summary of measured outcomes (positive or negative).
