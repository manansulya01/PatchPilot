# PatchPilot

**Autonomous software maintenance, with evidence.**

PatchPilot is being built to help developers keep software repositories healthy: understand a codebase, find maintenance problems, investigate failures, propose minimal repairs, verify changes, and prepare reviewable pull requests.

> **Current status: early MVP.** PatchPilot currently includes a debugging workspace, optional model-assisted analysis, heuristic patch preflight, evidence export, and a read-only local repository inventory CLI. GitHub repository connection, automated vulnerability checks, patch application, isolated test execution, and pull-request automation are planned—not yet implemented.

## The product

Software maintenance is fragmented across dependency alerts, CI failures, test suites, code review, and issue trackers. Developers still have to investigate issues, decide what to change, validate the result, and coordinate the repair.

PatchPilot aims to bring that workflow together:

1. **Understand** a repository and its health signals.
2. **Investigate** concrete bugs and maintenance tasks.
3. **Repair** with minimal, reviewable changes.
4. **Verify** using approved checks in isolated environments.
5. **Deliver** a pull request with diffs, logs, risks, and provenance.
6. **Monitor** for regressions.

Our first product wedge is dependency maintenance with regression-aware pull requests, starting with GitHub repositories and Python projects. See [Product Vision](docs/PRODUCT_VISION.md) and [Build Roadmap](docs/ROADMAP.md).

## Current features

- Dark, responsive debugging workspace.
- Example bug scenarios.
- Optional model-assisted root-cause analysis and patch proposals.
- Optional second-pass skeptical review.
- Provider-agnostic connection to OpenAI-compatible model APIs.
- Support for hosted model APIs and local model servers.
- Credentials held in server memory and never returned by the configuration API.
- Explicit disclosure when source code is sent to an external model provider.
- Heuristic patch preflight for selected risky patterns and malformed or oversized diffs.
- Downloadable JSON evidence report with SHA-256 fingerprints.
- Read-only local repository inventory for Python and Node.js ecosystems: manifests (`requirements*.txt/.in`, `pyproject.toml` including PEP 621/PEP 735/Poetry groups, `setup.cfg`, `Pipfile`, `package.json`), lockfiles (`package-lock.json`, `npm-shrinkwrap.json`, `yarn.lock` conservative, `pnpm-lock.yaml` when PyYAML is available, `uv.lock`, `poetry.lock`, `Pipfile.lock`), workspace/monorepo signals, test configuration, and GitHub Actions workflow files.
- Optional, read-only latest-stable version comparisons against the public PyPI and npm registries.
- Evidence-backed dependency scope classification: `DIRECT`, `TRANSITIVE` (only when lockfile evidence supports it), or `UNKNOWN` when evidence is insufficient; unmatched packages are never falsely labeled transitive.
- Python direct-dependency constraints are checked where the declared range uses supported PEP 440 syntax; npm ranges are retained as evidence but compatibility is left unknown.
- Deterministic maintenance findings engine with versioned schema, stable IDs, traceable evidence, and optional OSV advisory lookups (opt-in).
- Local repository intelligence dashboard (real backend data): add local repos, run scans, view findings/inventory/history/evidence, and dashboard summary.
- Backend hardening foundations: SQLAlchemy persistence with SQLite default and PostgreSQL compatibility, Alembic migrations, bearer auth with session expiry/revocation/rate limiting, repository ownership isolation, audit events/query/retention, durable scan job queue with restart recovery, security headers, and backup/recovery/API docs.
- Health endpoint and automated API tests.

## What is not implemented yet

- GitHub App repository connection, cloning, webhooks, and PR automation.
- Full advisory coverage (OSV opt-in client exists; GitHub Advisory DB/npm audit/PyPI enrichment and persistence still incomplete).
- Distributed/external worker service (current durable scan queue uses in-process worker thread with DB recovery); production-grade org/team management and SSO.
- Full PostgreSQL deployment/CI validation in all environments (local Docker PG migration/init validated).
- Applying proposed patches to a repository.
- Isolated verification runner / executing repository tests in sandbox.
- Automatic pull-request creation or merging.

**Verification honesty:** model output and heuristic findings are not execution evidence. Until an isolated runner actually executes checks and captures their results, verification remains **NOT RUN**.

## Run locally

Requires Python 3.11+. Create a virtual environment and install dependencies:

```powershell
py -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -m uvicorn app:app --reload
```

Open http://127.0.0.1:8000.

## Scan a local repository

The read-only inventory scans a project directory without importing or executing its code. It inventories supported Python/Node manifests, declared dependencies, resolved package versions from supported lockfiles, workspace/monorepo signals, test configuration, and GitHub Actions workflow files. Common generated folders are skipped, and file-count/file-size limits apply.

Supported manifests include `requirements*.txt/.in`, `pyproject.toml` (PEP 621 dependencies, PEP 735 dependency groups, Poetry dependencies/groups), `setup.cfg`, `Pipfile`, and `package.json`. Supported lockfiles include `package-lock.json`/`npm-shrinkwrap.json`, `yarn.lock` (conservative parsing), `pnpm-lock.yaml` (when PyYAML is available), `uv.lock`, `poetry.lock`, and `Pipfile.lock`. Unsupported or incomplete dependency metadata is reported explicitly in the output.

```powershell
.\.venv\Scripts\python.exe scripts/scan_repository.py "C:\path\to\your\repository"
```

To save a JSON report:

```powershell
.\.venv\Scripts\python.exe scripts/scan_repository.py "C:\path\to\your\repository" --output patchpilot-inventory.json
```

To opt in to public registry version comparisons:

```powershell
.\\.venv\\Scripts\\python.exe scripts\\scan_repository.py "C:\\path\\to\\your\\repository" --check-updates
```

To generate deterministic maintenance findings from the inventory:

```powershell
.\\.venv\\Scripts\\python.exe scripts\\scan_repository.py "C:\\path\\to\\your\\repository" --check-updates --findings
```

The default scan makes no network requests. `--check-updates` performs bounded public registry lookups; findings are deterministic and evidence-backed. Use `--max-update-checks 50` to lower the lookup limit (the allowed range is 1–200). Registry timeouts and unknown version formats are reported as `UNKNOWN`, never as `CURRENT`.

This is an inventory only. Dependency scope is evidence-based: `DIRECT` when a supported manifest or lockfile evidence declares it, `TRANSITIVE` only when lockfile evidence supports it, otherwise `UNKNOWN`. A package absent from scanned manifests is not falsely labeled transitive. It does not install packages, identify vulnerabilities, run tests, or prove repository health. Registry comparisons are informational: a newer version is not a security finding or a guarantee that an update is compatible.

## Connect a model (optional)

PatchPilot uses an OpenAI-compatible API interface, so it is not tied to one model company. You can connect a hosted provider or a local model server that exposes a compatible chat-completions endpoint.

For example, a local Ollama server commonly exposes:

- API base URL: `http://localhost:11434/v1`
- API key: a placeholder value if the client requires one
- Model ID: the exact model name installed locally

For a hosted provider, use its official HTTPS API base URL, API key, and exact model ID. Provider compatibility and supported parameters can vary.

You can configure the connection in the UI or through the private server environment. Keys are held in server memory only and are cleared when the server restarts. Live mode sends the bug report and source code to the configured model provider; do not submit private code unless you are authorised to send it there.

The optional second-pass review makes an additional model request. Disable it when you want to reduce latency or API usage.

## Demo mode

Demo mode does not call a model and uses deterministic illustrative output. It is useful for exploring the interface, but it does not semantically analyze your code.

## Deployment

The Dockerfile runs as a non-root user with a `/api/ready` healthcheck, and `docker-compose.yml` provides a production-shaped local deployment with a persistent data volume. A Docker-based Render blueprint is included in `render.yaml` and intentionally starts in demo-only mode. See `docs/DEPLOYMENT.md` for container, compose, Render, secret-management, and verification-backend guidance. Before enabling live model requests on a public deployment, add per-user rate limits, request-size limits, abuse/cost controls, and secure secret management.

## API

- `GET /api/health` — health status.
- `GET /api/config` — safe model connection status; never returns the API key.
- `POST /api/config` — set or clear the in-memory model connection.
- `POST /api/config/test` — send one small live request to test connectivity.
- `POST /api/analyze` — analyze a bug using demo mode or the configured model.

## Tests

```powershell
.\.venv\Scripts\python.exe -m pytest -q
```

## Safety principles

Untrusted repository code is never executed inside the FastAPI web process by verification: checks run only from a fixed allowlist, in a disposable copy (Docker container when available, explicitly-labelled local-copy backend only for trusted dev use), with timeouts, bounded logs, and no production secrets in the child environment. Model-generated shell commands are never executed directly. Repository changes are delivered as reviewable pull requests and require human approval; PatchPilot never merges automatically. See `docs/VERIFICATION.md`.

## Technology

- FastAPI + Uvicorn
- OpenAI-compatible chat-completions client interface
- Deterministic repository inventory and patch preflight

## License

MIT — see [LICENSE](LICENSE).
