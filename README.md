# PatchPilot

[![Tests](https://github.com/manansulya01/PatchPilot/actions/workflows/tests.yml/badge.svg)](https://github.com/manansulya01/PatchPilot/actions/workflows/tests.yml)

**Autonomous software maintenance, with evidence.**

PatchPilot's long-term goal is to keep software repositories healthy: find maintenance problems, explain their impact, propose minimal repairs, run approved checks in an isolated environment, and open reviewable pull requests with clear evidence.

> **Current status: early MVP / product pivot.** The current application is a verification-first debugging workspace. It accepts a manually supplied bug report and source snippet, proposes a diagnosis and patch, performs heuristic preflight checks, and exports an evidence report. GitHub repository connection, automated dependency freshness/vulnerability checks, patch application, isolated test execution, and pull-request creation are planned capabilities—not implemented features yet. A first read-only local manifest inventory CLI is now included.

## Product direction

Software maintenance is spread across dependency bots, security alerts, CI, tests, code review, and issue trackers. Developers still have to investigate failures, decide what to change, validate the result, and coordinate the repair.

PatchPilot aims to close that loop:

1. **Observe** repository health and maintenance signals.
2. **Understand** the issue and gather relevant evidence.
3. **Repair** with a minimal, reviewable change.
4. **Verify** using explicitly approved checks in an isolated environment.
5. **Deliver** a pull request with diffs, logs, risks, and provenance.
6. **Monitor** for regressions after the change.

Our first product wedge is **dependency maintenance with regression-aware pull requests**, starting with GitHub repositories and Python projects. See [Product Vision](docs/PRODUCT_VISION.md) and [Build Roadmap](docs/ROADMAP.md).

## Current MVP features

- Dark, responsive debugging workspace.
- Example bug scenarios for trying the interface.
- Nebius Token Factory integration through the OpenAI-compatible chat completions API.
- Server-side API key handling; keys are held in process memory and are not written to disk.
- User-triggered one-request live connection test reports the selected model and latency without exposing credentials.
- Separate `PATCHPILOT_ALLOW_LIVE_INFERENCE` kill switch blocks billable model requests even if server-side credentials are present.
- HTTPS-only Nebius endpoint validation (HTTP is allowed only for loopback development).
- Clear distinction between live-model and deterministic demo modes.
- Explicit notice that live mode sends the bug report and source code to Nebius for inference.
- Optional second-pass adversarial review of a proposed patch.
- Heuristic patch preflight for selected risky patterns and malformed or oversized diffs.
- Downloadable JSON evidence report with SHA-256 fingerprints.
- Health endpoint and automated API tests.

## What the current MVP does not do

- It does not connect to or clone GitHub repositories.
- It does not automatically scan dependencies or vulnerabilities.
- It does not apply patches to a repository.
- It does not execute model-generated code or run project tests.
- It does not provide a sandbox or prove a patch is safe.
- It does not automatically create or merge pull requests.

**Verification honesty:** model output and heuristic findings are not execution evidence. Until a future isolated runner actually executes checks and captures their results, verification remains **NOT RUN**.

## Run locally

Requires Python 3.11+. The app loads an optional local `.env` file. Copy `.env.example` to `.env` and fill it in only on your own machine.

```powershell
py -m venv .venv
.\\.venv\\Scripts\\python.exe -m pip install -r requirements.txt
.\\.venv\\Scripts\\python.exe -m uvicorn app:app --reload
```

Open http://127.0.0.1:8000.

## Read-only local repository inventory\n\nThe first repository-intelligence feature scans a local project directory without importing or executing project code. It inventories supported manifests, declared Python/npm dependencies, test configuration, and GitHub Actions workflow files. Generated folders such as `.git`, `node_modules`, and virtual environments are skipped. The scan is bounded by file-count and file-size limits.\n\n```powershell\n.\\.venv\\Scripts\\python.exe scripts/scan_repository.py C:\\path\\to\\your\\repository\n```\n\nTo save the JSON report:\n\n```powershell\n.\\.venv\\Scripts\\python.exe scripts/scan_repository.py C:\\path\\to\\your\\repository --output patchpilot-inventory.json\n```\n\nThis is an inventory only: it does not run tests, inspect package registries, identify vulnerabilities, or prove repository health.\n\n## Demo deployment

A Docker-based Render blueprint is included in `render.yaml`. Import this repository in Render and create the service from the blueprint. It deploys in demo-only mode and disables live inference and public changes to model credentials.

Do not enable live inference on an unrestricted public service. Add authentication, rate limits, CSRF protections, and appropriate access controls first.

## Enable live Nebius inference locally

For a guided account/API-key setup and safe command-line preflight, follow [the Nebius setup checklist](docs/NEBIUS_SETUP.md).

```powershell
.\\.venv\\Scripts\\python.exe scripts/check_nebius.py
```

The preflight checks the model catalog and sends one small real inference request without printing credentials. It can consume a small amount of account usage.

1. Obtain access to Nebius Token Factory and confirm that your account can call an NVIDIA Nemotron model.
2. In PatchPilot, open **Model connection**, enter your API key and the exact model ID available to your account.
3. Click **Test live call** to confirm one real request succeeds. This tests connectivity only, not code correctness.
4. Select **Live Nemotron** and submit a bug report.

Suggested starting model ID: `nvidia/Nemotron-3_5-Lightning` (confirm it is available to your account). Default API base URL: `https://api.tokenfactory.nebius.com/v1`. The app does not silently switch models.

Never commit API keys, share them in screenshots, or place them in frontend JavaScript. Live mode sends the bug report and source code to Nebius Token Factory. Do not submit secrets, proprietary code, or personal data unless you are authorised to send them to that service.

## Current workflow

1. Describe the observed bug and provide the relevant source code.
2. PatchPilot asks the configured model for a root-cause analysis, minimal unified diff, regression-test proposal, and explicit risks.
3. In live mode, an optional second model call critiques the proposed patch and identifies assumptions or missing regression cases.
4. Review the **Patch preflight** findings. This is a small heuristic review aid, not a security boundary.
5. Export the evidence report and validate the proposal in a separately isolated environment.

## API

- `GET /api/health` — health and connection status.
- `GET /api/config` — safe configuration status; never returns the API key.
- `POST /api/config` — set or clear the in-memory model connection.
- `POST /api/config/test` — send one small live completion to verify connectivity.
- `POST /api/analyze` — analyze a bug using demo mode or the configured model.

## Tests

```powershell
.\\.venv\\Scripts\\python.exe -m pytest -q
```

## Safety principles for the planned platform

Untrusted repository code must never execute inside the FastAPI web process or on its host. A future test runner must use disposable, resource-limited isolation, least privilege, restricted network access, timeouts, bounded logs, and no production secrets. Model-generated shell commands must not be executed directly. Repository changes should be delivered as reviewable pull requests and require human approval.

## Technology

- FastAPI + Uvicorn
- OpenAI Python SDK against Nebius Token Factory's OpenAI-compatible endpoint
- NVIDIA Nemotron model selected by the user from their available model catalog

## License

MIT — see [LICENSE](LICENSE).
