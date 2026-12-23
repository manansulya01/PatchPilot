# PatchPilot — Build Roadmap

This roadmap deliberately separates what exists today from what must be built. Do not describe future capabilities as implemented.

## Current baseline (existing MVP)

The repository currently contains a FastAPI debugging workspace with:
- Manual bug report and source-snippet input
- Demo mode with deterministic illustrative output
- Optional provider-agnostic model inference through an OpenAI-compatible API
- Optional second-pass model critique
- Heuristic patch preflight
- JSON evidence export and SHA-256 fingerprints
- No repository checkout, patch application, sandbox, or actual test execution

The existing app is a useful prototype for the evidence-first report experience. It is not yet the autonomous maintenance platform described in the product vision.

## Phase 0 — Product foundation

- [x] Preserve the existing PatchPilot repository and its evidence-first philosophy.
- [x] Define the autonomous maintenance product direction.
- [x] Update the public README and positioning to distinguish current MVP from planned platform.
- [x] Add architecture decision records for repository access, execution isolation, and evidence states.

## Phase 1 — Repository understanding (read-only)

Goal: connect a GitHub repository and produce a trustworthy inventory without executing repository code.

- GitHub App or narrowly scoped OAuth installation with least-privilege permissions.
- Repository selection and connection status.
- Read repository metadata, default branch, manifests, lockfiles, CI workflows, and test configuration.
- [x] Add local read-only manifest inventory CLI for Python and Node.js.
- [x] Improve Python and Node.js manifest/lockfile parsing, workspace/monorepo detection, unsupported/incomplete reporting, and evidence-based dependency scope classification (DIRECT/TRANSITIVE/UNKNOWN only when supported).
- [ ] Parse supported ecosystems more deeply (broader workspace member expansion, additional lockfile fidelity, and ecosystem-specific edge cases).
- [x] Produce a local repository inventory and maintenance findings (CLI + API + persisted scans).
- [x] Store installation credentials securely; never expose tokens to the browser or logs. (Encrypted at rest; askpass reads token from subprocess env only.)
- [x] Add tests using fixtures and mocked GitHub responses.

Acceptance criteria:
- A user can connect one repository and see detected language, package manifests, dependency counts, test commands discovered from configuration, and scan timestamp.
- The scanner does not execute repository scripts.
- Missing or unsupported files are reported as unknown, not guessed.

## Phase 2 — Maintenance findings

Goal: create actionable, traceable work items.

- [x] Compare resolved package versions with latest stable public PyPI/npm releases (informational only; no install or compatibility claim).
- [x] Match direct dependencies to supported manifests and evaluate parseable Python PEP 440 constraints.
- [x] Keep unmatched packages explicitly unclassified; do not infer transitivity from absence.
- [x] Add deterministic findings engine with versioned schema, stable IDs, evidence, severity/confidence, and scan-time deduplication.
- [x] Add opt-in OSV advisory lookup and normalized advisory-to-finding ingestion (no vulnerability finding without advisory match).
- [ ] Ingest GitHub Dependabot alerts where permission and API access allow.
- [ ] Explain update impact and classify severity with richer impact analysis.
- [ ] Persist findings across scans with lifecycle management/deduplication history.
- [ ] Let maintainers dismiss, snooze, or mark findings as accepted risk.
- [ ] Add repository-specific maintenance policy.

Acceptance criteria:
- Every finding links to a source file or provider alert.
- Version comparisons are deterministic.
- AI explanations are clearly separated from source facts.
- No patch is generated when package identity or target version is ambiguous.

## Phase 3 — Repair proposal and pull request

Status: implemented through Milestones 7–10 (deterministic repair plans,
candidate patches with hashing/validation, approval-gated PR creation via
the GitHub Git Data API; dry-run planning supported, never auto-merged).

Goal: create a minimal, reviewable branch and PR.

- Generate a proposed dependency update using deterministic package tooling.
- Review release notes and breaking changes where available.
- Create a dedicated branch.
- Produce a PR containing rationale, changed files, risks, and planned checks.
- Require human review; no automatic merge.

Acceptance criteria:
- Patch diff is reproducible and hashed.
- PR links back to the PatchPilot task.
- The app reports a proposal as unverified until checks run.

## Phase 4 — Isolated verification runner

Goal: execute only approved checks in a disposable environment.

Security requirements:
- Never execute repository code inside the FastAPI web process or on its host.
- Use ephemeral, isolated containers or equivalent sandbox workers.
- Run as non-root with CPU, memory, process, disk, and wall-clock limits.
- Restrict network access by default; allow only explicitly configured package registries when required.
- Do not mount host credentials, Docker socket, home directory, or production secrets.
- Treat logs and test output as untrusted data.
- Use a fixed allowlist of commands or maintainer-configured commands; never execute arbitrary commands suggested by a model.
- Destroy the environment after the run.

Evidence requirements:
- Record command, working directory, image/runtime version, start/end time, exit code, timeout state, and bounded stdout/stderr.
- Distinguish NOT RUN, RUNNING, PASSED, FAILED, TIMED OUT, BLOCKED, and ERROR.
- A green result means only that the recorded checks passed in the recorded environment; it does not prove the patch is bug-free or secure.

Acceptance criteria:
- A deliberately failing regression test fails before the repair and passes after the repair in the same controlled test setup. _(Foundation implemented: baseline/patched verification modes in a disposable copy; see `docs/VERIFICATION.md`.)_
- Logs and metadata are downloadable and linked to the exact patch hash. _(Implemented via verification run records keyed by patch SHA-256.)_
- Sandbox escape and secret-isolation review is completed before enabling untrusted public repositories. _(Pending: Docker backend is network-less and resource-limited, local-copy backend is dev/trusted-only; dedicated non-root container user still required.)_

## Phase 5 — Continuous maintenance

Status: scheduled scans and health trends implemented (Milestone 11); CI-failure ingestion, regression monitoring, and notifications remain planned.

- Scheduled scans. _(Implemented: per-repository schedule with due-scan sweep in the scan worker.)_
- CI failure ingestion.
- Regression monitoring after merge.
- Maintenance queue and repository health trends. _(Health trends implemented; queue views partial via findings/scans.)_
- Team notifications and configurable policies.

## Phase 6 — Expand beyond dependency maintenance

Only after the first wedge has paying, retained users:
- Reproducible bug triage from CI failures
- Framework and runtime migration assistance
- Test-gap discovery
- Safe code modernization
- Security remediation workflows

## Initial non-goals

- Automatic merging
- Supporting every language and package manager
- Running arbitrary user commands on shared infrastructure
- Claiming complete vulnerability detection
- Fully autonomous production changes

## First validation plan

Before building a large platform:
1. Interview 10–15 maintainers of small GitHub repositories.
2. Ask them to show the last three maintenance chores they handled.
3. Identify time spent on dependency updates, failing CI, and regression verification.
4. Test a clickable workflow prototype with 5 maintainers.
5. Seek 3 design partners willing to connect a non-critical repository.
6. Measure whether the generated PR and evidence reduce real maintenance time.
