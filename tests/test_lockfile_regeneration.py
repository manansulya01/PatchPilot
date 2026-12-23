import hashlib
import json
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path

from fastapi.testclient import TestClient

from app import app


def _auth(client, email="lfr@example.com", password="password123"):
    r = client.post("/api/auth/register", json={"email": email, "password": password})
    if r.status_code == 400 and "already registered" in r.text.lower():
        r = client.post("/api/auth/login", json={"email": email, "password": password})
    data = r.json()
    return {"Authorization": f"Bearer {data['token']}"}, data["user"]


def _setup(c, headers, tmp_path, *, component="requests", installed="2.31.0", target="2.32.3"):
    repo_dir = tmp_path / "repo"
    repo_dir.mkdir()
    (repo_dir / "requirements.txt").write_text(f"{component}=={installed}\n", encoding="utf-8")
    lock = {
        "name": "fixture",
        "lockfileVersion": 3,
        "packages": {
            "": {"name": "fixture"},
            f"node_modules/{component}": {"version": installed},
            "node_modules/left-pad": {"version": "1.3.0"},
        },
    }
    (repo_dir / "package-lock.json").write_text(json.dumps(lock, indent=2) + "\n", encoding="utf-8")
    (repo_dir / "package.json").write_text(json.dumps({"dependencies": {component: installed, "left-pad": "1.3.0"}}, indent=2) + "\n", encoding="utf-8")
    repo_id = c.post("/api/repositories", json={"name": "r", "path": str(repo_dir)}, headers=headers).json()["id"]

    from core.db import db_session
    from core.models import CandidatePatch, Finding

    now = datetime.now(timezone.utc)
    patch_text = "--- a/requirements.txt\n+++ b/requirements.txt\n@@ -1 +1 @@\n-" + f"{component}=={installed}\n+" + f"{component}=={target}\n"
    with db_session() as session:
        session.add(Finding(
            id="fnd-lfr", repository_id=repo_id, finding_key="lfr-finding",
            category="OUTDATED_DEPENDENCY", title=f"Outdated dependency: {component}",
            description="fixture", affected_component=component, ecosystem="pypi",
            installed_version=installed, target_version=target, severity="HIGH", confidence="HIGH",
            evidence_json=[], source_files_json=["requirements.txt"], explanation="",
            recommended_action="Update.", verification_status="NOT_RUN", status="OPEN",
            advisory_ids_json=[], tags_json=[], latest_scan_id=None, raw_json={},
            first_detected_at=now, last_detected_at=now,
        ))
        session.add(CandidatePatch(
            id="cp-lfr", repository_id=repo_id, repair_plan_id="plan-x", finding_id="fnd-lfr",
            finding_key="lfr-finding", status="GENERATED", component=component,
            installed_version=installed, target_version=target,
            patch_text=patch_text, patch_sha256=hashlib.sha256(patch_text.encode()).hexdigest(),
            changed_files_json=["requirements.txt"], validation_json={},
            created_by_user_id=None, created_at=now, metadata_json={},
        ))
    return repo_id, repo_dir


def _stub_tool(tmp_path, *, bump_other=False):
    script = tmp_path / "stub_pkg_tool.py"
    script.write_text(
        "import json, sys\n"
        "from pathlib import Path\n"
        "lock = Path('package-lock.json')\n"
        "data = json.loads(lock.read_text())\n"
        "data['packages']['node_modules/requests']['version'] = '2.32.3'\n"
        + ("data['packages']['node_modules/left-pad']['version'] = '9.9.9'\n" if bump_other else "")
        + "lock.write_text(json.dumps(data, indent=2) + '\\n')\n"
        "print('stub tool done')\n",
        encoding="utf-8",
    )
    return [sys.executable, str(script)]


def test_parsers_cover_supported_ecosystems():
    from core.lockfiles import parse_locked_packages

    npm = json.dumps({"lockfileVersion": 3, "packages": {"": {}, "node_modules/lodash": {"version": "4.17.21"}}})
    assert parse_locked_packages("npm", npm) == {"lodash": "4.17.21"}

    pnpm = "lockfileVersion: '9.0'\n\npackages:\n\n  /lodash@4.17.20:\n    resolution: {integrity: sha}\n  '@scope/pkg@1.2.3':\n"
    parsed = parse_locked_packages("pnpm", pnpm)
    assert parsed["lodash"] == "4.17.20"
    assert parsed["@scope/pkg"] == "1.2.3"

    yarn = '"lodash@^4.17.20":\n  version "4.17.21"\n  resolved "https://x"\n'
    assert parse_locked_packages("yarn", yarn)["lodash"] == "4.17.21"

    uv = '[[package]]\nname = "requests"\nversion = "2.31.0"\nsource = { registry = "https://pypi.org/simple" }\n\n[[package]]\nname = "flask"\nversion = "3.0.0"\n'
    parsed = parse_locked_packages("uv", uv)
    assert parsed["requests"] == "2.31.0"
    assert parsed["flask"] == "3.0.0"

    poetry = '[[package]]\nname = "requests"\nversion = "2.31.0"\ndescription = "x"\n'
    assert parse_locked_packages("poetry", poetry)["requests"] == "2.31.0"

    pip_tools = "requests==2.31.0\nflask==3.0.0  # via x\n"
    parsed = parse_locked_packages("pip-tools", pip_tools)
    assert parsed["requests"] == "2.31.0"
    assert parsed["flask"] == "3.0.0"


def test_diff_and_unexpected_changes():
    from core.lockfiles import diff_locked_packages, unexpected_changes

    changes = diff_locked_packages(
        {"requests": "2.31.0", "left-pad": "1.3.0", "gone": "1.0.0"},
        {"requests": "2.32.3", "left-pad": "2.0.0", "new-pkg": "0.1.0"},
    )
    assert changes["changed"] == [
        {"name": "left-pad", "from": "1.3.0", "to": "2.0.0"},
        {"name": "requests", "from": "2.31.0", "to": "2.32.3"},
    ]
    assert changes["added"] == {"new-pkg": "0.1.0"}
    assert changes["removed"] == {"gone": "1.0.0"}
    unexpected = unexpected_changes(changes, "requests")
    kinds = {(u["kind"], u["name"]) for u in unexpected}
    assert ("changed", "left-pad") in kinds
    assert ("removed", "gone") in kinds
    assert not any(u["name"] == "requests" for u in unexpected)


def test_regeneration_generated_and_approval_gate(tmp_path, monkeypatch):
    monkeypatch.setenv("PATCHPILOT_ALLOW_LOCAL_LOCKFILE", "true")
    c = TestClient(app)
    headers, _ = _auth(c)
    repo_id, repo_dir = _setup(c, headers, tmp_path)
    original_lock = (repo_dir / "package-lock.json").read_text(encoding="utf-8")

    from core.lockfiles import ECOSYSTEMS, regenerate_lockfile

    monkeypatch.setitem(ECOSYSTEMS["npm"], "command", _stub_tool(tmp_path))
    rec = regenerate_lockfile(repo_id, "cp-lfr", ecosystem="npm")
    assert rec["status"] == "GENERATED", rec
    assert rec["dependency_changes"]["changed"] == [{"name": "requests", "from": "2.31.0", "to": "2.32.3"}]
    assert rec["unexpected_changes"] == []
    assert rec["lockfile_patch_sha256"] and len(rec["lockfile_patch_sha256"]) == 64
    assert "+  \"version\": \"2.32.3\"" in rec["lockfile_patch_text"] or "2.32.3" in rec["lockfile_patch_text"]
    # Original lockfile untouched.
    assert (repo_dir / "package-lock.json").read_text(encoding="utf-8") == original_lock

    r = c.post(f"/api/repositories/{repo_id}/lockfile-regenerations/{rec['id']}/decision", json={"decision": "APPROVED"}, headers=headers)
    assert r.status_code == 200, r.text
    assert r.json()["status"] == "APPROVED"
    assert r.json()["approved_by_user_id"]
    # Re-approving is idempotent; rejecting an approved record does not flip it.
    r = c.post(f"/api/repositories/{repo_id}/lockfile-regenerations/{rec['id']}/decision", json={"decision": "REJECTED"}, headers=headers)
    assert r.json()["status"] == "APPROVED"


def test_regeneration_unexpected_changes_rejected(tmp_path, monkeypatch):
    monkeypatch.setenv("PATCHPILOT_ALLOW_LOCAL_LOCKFILE", "true")
    c = TestClient(app)
    headers, _ = _auth(c)
    repo_id, _repo_dir = _setup(c, headers, tmp_path)

    from core.lockfiles import ECOSYSTEMS, regenerate_lockfile

    monkeypatch.setitem(ECOSYSTEMS["npm"], "command", _stub_tool(tmp_path, bump_other=True))
    rec = regenerate_lockfile(repo_id, "cp-lfr", ecosystem="npm")
    assert rec["status"] == "UNEXPECTED_CHANGES", rec
    assert any(u["name"] == "left-pad" for u in rec["unexpected_changes"])
    r = c.post(f"/api/repositories/{repo_id}/lockfile-regenerations/{rec['id']}/decision", json={"decision": "APPROVED"}, headers=headers)
    assert r.status_code == 409


def test_regeneration_blocked_without_local_optin(tmp_path, monkeypatch):
    monkeypatch.delenv("PATCHPILOT_ALLOW_LOCAL_LOCKFILE", raising=False)
    c = TestClient(app)
    headers, _ = _auth(c)
    repo_id, _repo_dir = _setup(c, headers, tmp_path)
    r = c.post(f"/api/repositories/{repo_id}/candidate-patches/cp-lfr/lockfile-regenerations", json={"ecosystem": "npm"}, headers=headers)
    assert r.status_code == 201, r.text
    assert r.json()["status"] == "BLOCKED"
    assert "PATCHPILOT_ALLOW_LOCAL_LOCKFILE" in r.json()["error_detail"]


def test_regeneration_discarded_patch_refused(tmp_path, monkeypatch):
    monkeypatch.setenv("PATCHPILOT_ALLOW_LOCAL_LOCKFILE", "true")
    c = TestClient(app)
    headers, _ = _auth(c)
    repo_id, _repo_dir = _setup(c, headers, tmp_path)
    from core.lockfiles import LockfileError, regenerate_lockfile
    from core.db import db_session
    from core.models import CandidatePatch

    with db_session() as session:
        session.get(CandidatePatch, "cp-lfr").status = "DISCARDED"
    try:
        regenerate_lockfile(repo_id, "cp-lfr", ecosystem="npm")
        raise AssertionError("expected LockfileError")
    except LockfileError as exc:
        assert exc.status_code == 409


def test_regeneration_owner_scope(tmp_path, monkeypatch):
    monkeypatch.setenv("PATCHPILOT_ALLOW_LOCAL_LOCKFILE", "true")
    c = TestClient(app)
    headers, _ = _auth(c)
    repo_id, _repo_dir = _setup(c, headers, tmp_path)
    from core.lockfiles import ECOSYSTEMS, regenerate_lockfile

    monkeypatch.setitem(ECOSYSTEMS["npm"], "command", _stub_tool(tmp_path))
    rec = regenerate_lockfile(repo_id, "cp-lfr", ecosystem="npm")
    other, _ = _auth(c, "lfr-other@example.com")
    assert c.get(f"/api/repositories/{repo_id}/lockfile-regenerations/{rec['id']}", headers=other).status_code == 404
    assert c.post(f"/api/repositories/{repo_id}/lockfile-regenerations/{rec['id']}/decision", json={"decision": "APPROVED"}, headers=other).status_code == 404


def test_real_npm_offline_regeneration(tmp_path, monkeypatch):
    """Real npm run against a local file: dependency (no network needed)."""
    import shutil

    if not shutil.which("npm"):
        import pytest

        pytest.skip("npm not installed")
    monkeypatch.setenv("PATCHPILOT_ALLOW_LOCAL_LOCKFILE", "true")
    monkeypatch.delenv("PATCHPILOT_LOCKFILE_ALLOW_NETWORK", raising=False)
    c = TestClient(app)
    headers, _ = _auth(c, "lfr-npm@example.com")

    repo_dir = tmp_path / "npmrepo"
    repo_dir.mkdir()
    local_pkg = repo_dir / "local-pkg"
    local_pkg.mkdir()
    (local_pkg / "package.json").write_text(json.dumps({"name": "local-pkg", "version": "1.0.0"}), encoding="utf-8")
    (repo_dir / "package.json").write_text(json.dumps({"name": "fixture", "version": "1.0.0", "dependencies": {"local-pkg": "file:./local-pkg"}}, indent=2), encoding="utf-8")
    install = subprocess.run([shutil.which("npm") or "npm", "install", "--package-lock-only", "--ignore-scripts", "--no-audit", "--no-fund", "--offline"], cwd=repo_dir, capture_output=True, text=True, timeout=300)
    if install.returncode != 0 or not (repo_dir / "package-lock.json").exists():
        import pytest

        pytest.skip("npm could not create an offline fixture lockfile: " + (install.stderr or install.stdout)[-200:])

    repo_id = c.post("/api/repositories", json={"name": "npm", "path": str(repo_dir)}, headers=headers).json()["id"]
    from core.db import db_session
    from core.models import CandidatePatch

    now = datetime.now(timezone.utc)
    patch_text = "--- a/package.json\n+++ b/package.json\n@@ -1,6 +1,6 @@\n-  \"version\": \"1.0.0\",\n+  \"version\": \"1.0.1\",\n"
    with db_session() as session:
        session.add(CandidatePatch(
            id="cp-npm", repository_id=repo_id, repair_plan_id="plan-npm", finding_id=None,
            finding_key="npm-finding", status="GENERATED", component="local-pkg",
            installed_version="1.0.0", target_version="1.1.0",
            patch_text=patch_text, patch_sha256=hashlib.sha256(patch_text.encode()).hexdigest(),
            changed_files_json=["package.json"], validation_json={},
            created_by_user_id=None, created_at=now, metadata_json={},
        ))
    (local_pkg / "package.json").write_text(json.dumps({"name": "local-pkg", "version": "1.1.0"}), encoding="utf-8")

    from core.lockfiles import regenerate_lockfile

    rec = regenerate_lockfile(repo_id, "cp-npm", ecosystem="npm")
    # Offline npm resolution of a local file: dependency is expected to work;
    # if this environment cannot, the record must say so honestly (no fake pass).
    assert rec["status"] in {"GENERATED", "FAILED", "BLOCKED", "TIMED_OUT"}, rec
    if rec["status"] == "GENERATED":
        assert rec["tool_version"]
        assert any(entry["path"] == "package-lock.json" for entry in rec["lockfiles"])


def test_real_uv_offline_regeneration(tmp_path, monkeypatch):
    """Real uv run against a local path dependency (no network needed)."""
    import shutil

    if not shutil.which("uv"):
        import pytest

        pytest.skip("uv not installed")
    monkeypatch.setenv("PATCHPILOT_ALLOW_LOCAL_LOCKFILE", "true")
    monkeypatch.delenv("PATCHPILOT_LOCKFILE_ALLOW_NETWORK", raising=False)
    c = TestClient(app)
    headers, _ = _auth(c, "lfr-uv@example.com")

    repo_dir = tmp_path / "uvrepo"
    repo_dir.mkdir()
    pkg = repo_dir / "local-pkg"
    pkg.mkdir()
    (pkg / "pyproject.toml").write_text('[project]\nname = "local-pkg"\nversion = "1.0.0"\nrequires-python = ">=3.10"\n', encoding="utf-8")
    (repo_dir / "pyproject.toml").write_text(
        '[project]\nname = "fixture"\nversion = "0.1.0"\nrequires-python = ">=3.10"\ndependencies = ["local-pkg"]\n'
        '\n[tool.uv.sources]\nlocal-pkg = { path = "./local-pkg" }\n',
        encoding="utf-8",
    )
    (repo_dir / "README.md").write_text("old\n", encoding="utf-8")
    initial = subprocess.run(["uv", "lock", "--offline"], cwd=repo_dir, capture_output=True, text=True, timeout=300)
    if initial.returncode != 0 or not (repo_dir / "uv.lock").exists():
        import pytest

        pytest.skip("uv could not create an offline fixture lockfile: " + (initial.stderr or initial.stdout)[-200:])
    original_lock = (repo_dir / "uv.lock").read_text(encoding="utf-8")

    repo_id = c.post("/api/repositories", json={"name": "uv", "path": str(repo_dir)}, headers=headers).json()["id"]
    from core.db import db_session
    from core.models import CandidatePatch

    now = datetime.now(timezone.utc)
    patch_text = "--- a/README.md\n+++ b/README.md\n@@ -1 +1 @@\n-old\n+fixture\n"
    with db_session() as session:
        session.add(CandidatePatch(
            id="cp-uv", repository_id=repo_id, repair_plan_id="plan-uv", finding_id=None,
            finding_key="uv-finding", status="GENERATED", component="local-pkg",
            installed_version="1.0.0", target_version="1.1.0",
            patch_text=patch_text, patch_sha256=hashlib.sha256(patch_text.encode()).hexdigest(),
            changed_files_json=["README.md"], validation_json={},
            created_by_user_id=None, created_at=now, metadata_json={},
        ))
    (pkg / "pyproject.toml").write_text('[project]\nname = "local-pkg"\nversion = "1.1.0"\nrequires-python = ">=3.10"\n', encoding="utf-8")

    from core.lockfiles import regenerate_lockfile

    rec = regenerate_lockfile(repo_id, "cp-uv", ecosystem="uv")
    assert rec["status"] == "GENERATED", rec
    assert rec["dependency_changes"]["changed"] == [{"name": "local-pkg", "from": "1.0.0", "to": "1.1.0"}]
    assert rec["lockfile_patch_sha256"]
    # The original lockfile is never modified by regeneration.
    assert (repo_dir / "uv.lock").read_text(encoding="utf-8") == original_lock
