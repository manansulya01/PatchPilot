import difflib
import hashlib
from datetime import datetime, timezone

from fastapi.testclient import TestClient

from app import app


def _auth(client, email="verify@example.com", password="password123"):
    r = client.post("/api/auth/register", json={"email": email, "password": password})
    if r.status_code == 400 and "already registered" in r.text.lower():
        r = client.post("/api/auth/login", json={"email": email, "password": password})
    data = r.json()
    return {"Authorization": f"Bearer {data['token']}"}, data["user"]


BUGGY = "def calculate(prices, discount):\n    return sum(round(p * (1 - discount), 2) for p in prices)\n"
FIXED = "def calculate(prices, discount):\n    return round(sum(prices) * (1 - discount), 2)\n"
TEST_FILE = (
    "from total import calculate\n"
    "\n"
    "def test_discount_applied_before_rounding():\n"
    "    assert calculate([10.005, 10.005], 0.10) == round(sum([10.005, 10.005]) * 0.9, 2)\n"
)


def _make_patch_text(old: str, new: str, filename: str) -> str:
    return "".join(
        difflib.unified_diff(
            old.splitlines(keepends=True),
            new.splitlines(keepends=True),
            fromfile=f"a/{filename}",
            tofile=f"b/{filename}",
        )
    )


def _setup(c, headers, tmp_path, extra_files=None):
    repo_dir = tmp_path / "repo"
    repo_dir.mkdir()
    files = {"total.py": BUGGY, "test_total.py": TEST_FILE, "requirements.txt": "requests==2.31.0\n"}
    files.update(extra_files or {})
    for name, content in files.items():
        (repo_dir / name).write_text(content, encoding="utf-8")
    r = c.post("/api/repositories", json={"name": "r", "path": str(repo_dir)}, headers=headers)
    repo_id = r.json()["id"]

    from core.db import db_session
    from core.models import Finding

    now = datetime.now(timezone.utc)
    with db_session() as session:
        session.add(Finding(
            id="fnd-verify", repository_id=repo_id, finding_key="verify-finding",
            category="OUTDATED_DEPENDENCY", title="Outdated dependency: requests",
            description="fixture", affected_component="requests", ecosystem="pypi",
            installed_version="2.31.0", target_version="2.32.3", severity="HIGH", confidence="HIGH",
            evidence_json=[], source_files_json=["requirements.txt"], explanation="",
            recommended_action="Update requests.", verification_status="NOT_RUN", status="OPEN",
            advisory_ids_json=[], tags_json=[], latest_scan_id=None, raw_json={},
            first_detected_at=now, last_detected_at=now,
        ))
    plan = c.post(f"/api/repositories/{repo_id}/findings/verify-finding/repair-plans", json={}, headers=headers).json()

    patch_text = _make_patch_text(BUGGY, FIXED, "total.py")
    from core.db import db_session
    from core.models import CandidatePatch

    with db_session() as session:
        session.add(CandidatePatch(
            id="cp-verify", repository_id=repo_id, repair_plan_id=plan["id"],
            finding_id="fnd-verify", finding_key="verify-finding", investigation_id=None,
            status="GENERATED", component="requests", installed_version="2.31.0", target_version="2.32.3",
            patch_text=patch_text, patch_sha256=hashlib.sha256(patch_text.encode()).hexdigest(),
            changed_files_json=["total.py"], base_commit_sha=None, validation_json={},
            created_by_user_id=None, created_at=now, metadata_json={},
        ))
    return repo_id, repo_dir, plan


def _local_backend(monkeypatch):
    monkeypatch.setenv("PATCHPILOT_VERIFICATION_BACKEND", "local")
    monkeypatch.setenv("PATCHPILOT_ALLOW_LOCAL_VERIFICATION", "true")


def _post_and_drain(c, headers, repo_id, payload):
    """POST a verification (queued by default), then drain via the worker."""
    from core.verification_worker import get_verification_worker

    resp = c.post(f"/api/repositories/{repo_id}/candidate-patches/cp-verify/verifications", json=payload, headers=headers)
    assert resp.status_code in (200, 201, 202), resp.text
    body = resp.json()
    if body.get("executed") is False or body.get("status") == "QUEUED":
        get_verification_worker().drain(max_jobs=10)
        fetched = c.get(f"/api/repositories/{repo_id}/verifications/{body['id']}", headers=headers)
        assert fetched.status_code == 200, fetched.text
        return fetched.json()
    return body


def test_verification_baseline_fails_and_patched_passes(tmp_path, monkeypatch):
    _local_backend(monkeypatch)
    c = TestClient(app)
    headers, _ = _auth(c)
    repo_id, repo_dir, _plan = _setup(c, headers, tmp_path)

    baseline = _post_and_drain(c, headers, repo_id, {"check_name": "pytest", "mode": "baseline"})

    assert baseline["status"] == "FAILED"
    assert baseline["exit_code"] not in (0, None)
    assert baseline["runner_kind"] == "local_copy_subprocess"
    assert baseline["patch_sha256"]

    patched = _post_and_drain(c, headers, repo_id, {"check_name": "pytest", "mode": "patched"})

    assert patched["status"] == "PASSED", patched
    assert patched["exit_code"] == 0
    assert "1 passed" in patched["stdout"]

    # Original source tree untouched
    assert (repo_dir / "total.py").read_text(encoding="utf-8") == BUGGY

    r = c.get(f"/api/repositories/{repo_id}/verifications/{patched['id']}", headers=headers)
    assert r.status_code == 200
    assert r.json()["status"] == "PASSED"
    r = c.get(f"/api/repositories/{repo_id}/candidate-patches/cp-verify/verifications", headers=headers)
    assert r.json()["total"] == 2


def test_verification_blocked_without_backend(tmp_path, monkeypatch):
    monkeypatch.setenv("PATCHPILOT_VERIFICATION_BACKEND", "docker")
    monkeypatch.delenv("PATCHPILOT_ALLOW_LOCAL_VERIFICATION", raising=False)
    monkeypatch.setattr("core.verification._docker_available", lambda: False)
    c = TestClient(app)
    headers, _ = _auth(c)
    repo_id, _repo_dir, _plan = _setup(c, headers, tmp_path)
    run = _post_and_drain(c, headers, repo_id, {"check_name": "pytest", "mode": "patched"})
    assert run["status"] == "BLOCKED"
    assert "Docker" in run["error_detail"]


def test_verification_rejects_unknown_check(tmp_path, monkeypatch):
    _local_backend(monkeypatch)
    c = TestClient(app)
    headers, _ = _auth(c)
    repo_id, _repo_dir, _plan = _setup(c, headers, tmp_path)
    r = c.post(f"/api/repositories/{repo_id}/candidate-patches/cp-verify/verifications", json={"check_name": "rm -rf /", "mode": "patched"}, headers=headers)
    assert r.status_code == 400


def test_verification_timeout_is_typed(tmp_path, monkeypatch):
    _local_backend(monkeypatch)
    monkeypatch.setenv("PATCHPILOT_VERIFICATION_TIMEOUT_SECONDS", "1")
    from core.config import reset_settings_cache
    reset_settings_cache()
    c = TestClient(app)
    headers, _ = _auth(c)
    repo_id, _repo_dir, _plan = _setup(c, headers, tmp_path, extra_files={"test_slow.py": "import time\ntime.sleep(30)\n\ndef test_slow():\n    assert True\n"})
    run = _post_and_drain(c, headers, repo_id, {"check_name": "pytest", "mode": "baseline"})
    assert run["status"] == "TIMED_OUT"
    assert run["timed_out"] is True


def test_verification_discarded_patch_blocked(tmp_path, monkeypatch):
    _local_backend(monkeypatch)
    c = TestClient(app)
    headers, _ = _auth(c)
    repo_id, _repo_dir, _plan = _setup(c, headers, tmp_path)
    r = c.post(f"/api/repositories/{repo_id}/candidate-patches/cp-verify/rollback", json={}, headers=headers)
    assert r.status_code == 200
    run = _post_and_drain(c, headers, repo_id, {"check_name": "pytest", "mode": "patched"})
    assert run["status"] == "BLOCKED"


def test_docker_command_shape_is_hardened(tmp_path):
    from core.verification import _docker_command

    cmd = _docker_command("patchpilot-verify-x", tmp_path, ["python", "-m", "pytest", "-q"], "python:3.12-slim")
    assert "--network" in cmd and "none" in cmd
    assert "--rm" in cmd
    assert "--cap-drop" in cmd
    assert cmd[-1] == "-q" and "python:3.12-slim" in cmd
    assert not any("PATCHPILOT" in part and "=" in part for part in cmd)


def test_scrubbed_env_excludes_secrets(tmp_path, monkeypatch):
    monkeypatch.setenv("PATCHPILOT_GITHUB_WEBHOOK_SECRET", "supersecret")
    monkeypatch.setenv("MY_API_TOKEN", "tok123")
    from core.verification import _scrubbed_env

    env = _scrubbed_env(tmp_path)
    assert "supersecret" not in " ".join(env.values())
    assert "tok123" not in " ".join(env.values())
