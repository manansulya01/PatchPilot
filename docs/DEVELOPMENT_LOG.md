# PatchPilot Development Log

## Milestone 1 - Complete repository intelligence (initial pass)

- Date: 2026-12-01 (local development)
- Milestone name: Milestone 1 - Complete repository intelligence
- Implemented features:
  - Expanded repository manifest parsing for Python: `requirements*.txt` / `requirements*.in` variants (broadened), `pyproject.toml` (PEP 621, PEP 735 `dependency-groups`, Poetry deps/groups), `setup.cfg` (`install_requires`, extras), `Pipfile`, plus detection of `setup.py` as incomplete/static-only.
  - Expanded lockfile interpretation: `package-lock.json` / `npm-shrinkwrap.json` (v1/v2/v3), `yarn.lock` (v1/berry conservative), `pnpm-lock.yaml` (when PyYAML available), `Pipfile.lock`, `uv.lock`, `poetry.lock`, `pdm.lock` where applicable.
  - Dependency scope classification: `DIRECT`, `TRANSITIVE` (only when lockfile evidence supports, e.g. npm lockfile v1 nested), and `UNKNOWN` when evidence is insufficient (no false transitive claims; truncated inventories force `UNKNOWN` for unmatched resolved packages).
  - Workspace/monorepo signals: npm workspaces in `package.json`, `pnpm-workspace.yaml`, `lerna.json`, `nx.json`, `turbo.json`, `uv` workspace patterns, Poetry package patterns recorded in inventory output.
  - Detection/reporting of unsupported manifests (e.g. `pom.xml`, `go.mod`) and incomplete parsing cases (setup.py, malformed files, reference files like `-r`) in structured output.
  - Structured inventory additions: `schema_version`, `workspaces`, `unsupported_manifests`, `incomplete` (bounded), improved limitations text and traceable evidence on dependencies.
- Files changed:
  - `repository_scanner.py` (major expansion)
  - `dependency_scope.py` (scope model: DIRECT/TRANSITIVE/UNKNOWN with evidence rules)
  - `tests/test_dependency_scope.py` (updated expectations)
  - `tests/test_repository_scanner_milestone1.py` (new)
- Tests executed:
  - `.venv\Scripts\python.exe -m pytest -q`
- Test results:
  - 61 passed, 1 warning (Starlette TestClient deprecation warning from transitive dependency) in local run.
- Commit SHA:
  - `4ba20f7` (milestone code), `8f075f2` (log SHA record), `46617512850` CI run confirmed green for pushed branch.
- CI result:
  - GitHub Actions `Tests` run `46617512850` (pull_request, product/autonomous-maintenance-engine) completed: **success**.
- Known limitations:
  - Yarn/pnpm parsing is conservative; direct/transitive classification is not inferred from those lockfiles alone in many cases.
  - npm constraint ranges are not evaluated (recorded as `UNKNOWN`) to avoid false compatibility claims.
  - Setup.py is detected but not executed or statically deeply analyzed.
  - Workspace members are scanned if present under root via filesystem walk, but external/out-of-root workspace expansion is not performed.
- Next milestone:
  - Milestone 2 - Maintenance findings engine (structured findings with evidence, dedupe, lifecycle).