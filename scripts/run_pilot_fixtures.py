"""Run reproducible pilot fixtures through the real scan/findings pipeline.

Creates three disposable repositories (Python, Node, mixed) with deliberately
planted problems, scans each through the API, and prints the resulting
findings plus timing so the pilot report records measured facts only.
"""
from __future__ import annotations

import json
import os
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

# Isolated DB + synchronous scans so the script is reproducible and never
# touches the developer's real data directory.
_DB_DIR = Path(tempfile.mkdtemp(prefix="pp-pilot-db-"))
os.environ["PATCHPILOT_DB_PATH"] = str(_DB_DIR / "pilot.db")
os.environ["PATCHPILOT_SCAN_INLINE"] = "true"
os.environ["PATCHPILOT_DISABLE_SCAN_WORKER"] = "true"
os.environ["PATCHPILOT_DISABLE_WEBHOOK_WORKER"] = "true"
os.environ["PATCHPILOT_DISABLE_VERIFICATION_WORKER"] = "true"

from fastapi.testclient import TestClient  # noqa: E402

from app import app  # noqa: E402


def _make_repo(root: Path, files: dict[str, str]) -> None:
    root.mkdir(parents=True, exist_ok=True)
    for name, content in files.items():
        target = root / name
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(content, encoding="utf-8")


def _fixtures(base: Path) -> dict[str, dict[str, str]]:
    return {
        "python": {
            "requirements.txt": "requests==2.31.0\nflask>=unknown-version\n",
            "pyproject.toml": "[tool.pytest.ini_options]\naddopts = \"-q\"\n",
            "app.py": "def main():\n    return 1\n",
            "test_app.py": "def test_ok():\n    assert True\n",
            "bad_lock.py": "x = 1\n",
        },
        "node": {
            "package.json": json.dumps({"name": "pilot-node", "version": "1.0.0", "scripts": {"test": "node test.js"}, "dependencies": {"left-pad": "1.3.0"}}, indent=2),
            "package-lock.json": "{ this is not valid json",
            "test.js": "console.log('ok');\n",
        },
        "mixed": {
            "requirements.txt": "requests==2.31.0\n",
            "package.json": json.dumps({"name": "pilot-mixed", "version": "1.0.0", "dependencies": {"lodash": "4.17.20"}}, indent=2),
            "pyproject.toml": "this is not valid toml [[[\n",
            "README.md": "# mixed fixture\n",
        },
    }


def main() -> None:
    base = Path(tempfile.mkdtemp(prefix="pp-pilot-"))
    fixtures = _fixtures(base)
    c = TestClient(app)
    reg = c.post("/api/auth/register", json={"email": "pilot@example.com", "password": "password123"})
    if reg.status_code == 400:
        reg = c.post("/api/auth/login", json={"email": "pilot@example.com", "password": "password123"})
    headers = {"Authorization": f"Bearer {reg.json()['token']}"}

    results = {}
    for name, files in fixtures.items():
        repo_dir = base / name
        _make_repo(repo_dir, files)
        repo = c.post("/api/repositories", json={"name": name, "path": str(repo_dir)}, headers=headers).json()
        started = time.perf_counter()
        scan_resp = c.post(f"/api/repositories/{repo['id']}/scans", json={"check_updates": False}, headers=headers)
        elapsed = time.perf_counter() - started
        scan_body = scan_resp.json() if scan_resp.headers.get("content-type", "").startswith("application/json") else {}
        scan_status = (scan_body.get("scan") or {}).get("status") or scan_body.get("status")
        if scan_status and scan_status not in {"COMPLETED", "FAILED"}:
            from core.verification_worker import get_verification_worker  # noqa: F401
            from core.scan_worker import ScanWorker

            ScanWorker().drain(max_jobs=5)
        findings = c.get(f"/api/repositories/{repo['id']}/findings?limit=200", headers=headers).json()
        items = findings.get("items", [])
        investigation = plan = None
        if items:
            first_key = items[0]["finding_key"]
            inv_resp = c.post(f"/api/repositories/{repo['id']}/findings/{first_key}/investigations", headers=headers)
            plan_resp = c.post(f"/api/repositories/{repo['id']}/findings/{first_key}/repair-plans", json={}, headers=headers)
            pipeline = c.get(f"/api/repositories/{repo['id']}/findings/{first_key}/pipeline", headers=headers).json()
            investigation = {
                "http": inv_resp.status_code,
                "facts": len((inv_resp.json() or {}).get("facts") or []) if inv_resp.status_code == 201 else 0,
                "unknowns": len((inv_resp.json() or {}).get("unknowns") or []) if inv_resp.status_code == 201 else 0,
            }
            plan = {
                "http": plan_resp.status_code,
                "strategy": (plan_resp.json() or {}).get("strategy") if plan_resp.status_code == 201 else None,
                "actionable": (plan_resp.json() or {}).get("actionable") if plan_resp.status_code == 201 else None,
                "blockers": len((plan_resp.json() or {}).get("blockers") or []) if plan_resp.status_code == 201 else None,
            }
            pipeline_stage = pipeline.get("current_stage")
        else:
            pipeline_stage = None
        results[name] = {
            "scan_http": scan_resp.status_code,
            "scan_seconds": round(elapsed, 2),
            "findings_total": findings.get("total"),
            "investigation": investigation,
            "repair_plan": plan,
            "pipeline_stage": pipeline_stage,
            "by_category": sorted({f["category"] for f in findings.get("items", [])}),
            "by_severity": sorted({f["severity"] for f in findings.get("items", [])}),
            "sample": [(f["category"], f["title"][:80]) for f in findings.get("items", [])][:8],
        }
    summary = {"base_dir": str(base), "results": results}
    out = ROOT / "docs" / "_pilot_run_latest.json"
    out.write_text(json.dumps(summary, indent=2), encoding="utf-8")
    print(json.dumps(summary, indent=2))


if __name__ == "__main__":
    main()
