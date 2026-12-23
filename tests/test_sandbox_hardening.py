import difflib
import hashlib
from datetime import datetime, timezone

from fastapi.testclient import TestClient

from app import app


def _auth(client, email="sandbox@example.com", password="password123"):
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


def _setup(c, headers, tmp_path, *, symlink_outside: bool = False):
    repo_dir = tmp_path / "repo"
    repo_dir.mkdir()
    (repo_dir / "total.py").write_text(BUGGY, encoding="utf-8")
    (repo_dir / "test_total.py").write_text(TEST_FILE, encoding="utf-8")
    (repo_dir / "requirements.txt").write_text("requests==2.31.0\n", encoding="utf-8")
    outside = tmp_path / "outside_secret.txt"
    outside.write_text("outside-the-repo\n", encoding="utf-8")
    if symlink_outside:
        try:
            (repo_dir / "escape_link.txt").symlink_to(outside)
        except OSError:
            try:
                import pytest as _pytest

                _pytest.skip("symlink creation unsupported on this platform/user")
            except Exception:
                raise

    r = c.post("/api/repositories", json={"name": "r", "path": str(repo_dir)}, headers=headers)
    repo_id = r.json()["id"]

    from core.db import db_session
    from core.models import Finding

    now = datetime.now(timezone.utc)
    with db_session() as session:
        session.add(Finding(
            id="fnd-sbx", repository_id=repo_id, finding_key="sbx-finding",
            category="OUTDATED_DEPENDENCY", title="Outdated dependency: requests",
            description="fixture", affected_component="requests", ecosystem="pypi",
            installed_version="2.31.0", target_version="2.32.3", severity="HIGH", confidence="HIGH",
            evidence_json=[], source_files_json=["requirements.txt"], explanation="",
            recommended_action="Update requests.", verification_status="NOT_RUN", status="OPEN",
            advisory_ids_json=[], tags_json=[], latest_scan_id=None, raw_json={},
            first_detected_at=now, last_detected_at=now,
        ))
    plan = c.post(f"/api/repositories/{repo_id}/findings/sbx-finding/repair-plans", json={}, headers=headers).json()

    patch_text = "".join(
        difflib.unified_diff(
            BUGGY.splitlines(keepends=True),
            FIXED.splitlines(keepends=True),
            fromfile="a/total.py",
            tofile="b/total.py",
        )
    )
    from core.models import CandidatePatch

    with db_session() as session:
        session.add(CandidatePatch(
            id="cp-sbx", repository_id=repo_id, repair_plan_id=plan["id"],
            finding_id="fnd-sbx", finding_key="sbx-finding", investigation_id=None,
            status="GENERATED", component="requests", installed_version="2.31.0", target_version="2.32.3",
            patch_text=patch_text, patch_sha256=hashlib.sha256(patch_text.encode()).hexdigest(),
            changed_files_json=["total.py"], base_commit_sha=None, validation_json={},
            created_by_user_id=None, created_at=now, metadata_json={},
        ))
    return repo_id, repo_dir, patch_text


def _local_backend(monkeypatch):
    monkeypatch.setenv("PATCHPILOT_VERIFICATION_BACKEND", "local")
    monkeypatch.setenv("PATCHPILOT_ALLOW_LOCAL_VERIFICATION", "true")


def test_verification_refuses_symlink_escape(tmp_path, monkeypatch):
    _local_backend(monkeypatch)
    c = TestClient(app)
    headers, _ = _auth(c)
    try:
        repo_id, repo_dir, _patch = _setup(c, headers, tmp_path, symlink_outside=True)
    except Exception:
        # Symlink creation may be privilege-gated (Windows sans Developer
        # Mode): simulate the predicate so the refusal path still runs.
        from pathlib import Path as _P

        _orig = _P.is_symlink
        monkeypatch.setattr(_P, "is_symlink", lambda self: _orig(self) or self.name == "escape_link.txt")
        repo_id, repo_dir, _patch = _setup(c, headers, tmp_path, symlink_outside=False)
        (repo_dir / "escape_link.txt").write_text("simulated link target\n", encoding="utf-8")
    from core.verification_worker import get_verification_worker

    r = c.post(
        f"/api/repositories/{repo_id}/candidate-patches/cp-sbx/verifications",
        json={"check_name": "pytest", "mode": "patched"}, headers=headers,
    )
    assert r.status_code == 202, r.text
    get_verification_worker().drain(max_jobs=10)
    run = c.get(f"/api/repositories/{repo_id}/verifications/{r.json()['id']}", headers=headers).json()
    assert run["status"] == "BLOCKED"
    assert "symbolic link" in run["error_detail"].lower()
    assert (repo_dir / "total.py").read_text(encoding="utf-8") == BUGGY


def test_verification_refuses_tampered_patch_text(tmp_path, monkeypatch):
    _local_backend(monkeypatch)
    c = TestClient(app)
    headers, _ = _auth(c)
    repo_id, _repo_dir, _patch = _setup(c, headers, tmp_path)

    from core.db import db_session
    from core.models import CandidatePatch

    with db_session() as session:
        rec = session.get(CandidatePatch, "cp-sbx")
        rec.patch_text = rec.patch_text + "\n# tampered after generation\n"

    from core.verification_worker import get_verification_worker

    r = c.post(
        f"/api/repositories/{repo_id}/candidate-patches/cp-sbx/verifications",
        json={"check_name": "pytest", "mode": "patched"}, headers=headers,
    )
    assert r.status_code == 202, r.text
    get_verification_worker().drain(max_jobs=10)
    run = c.get(f"/api/repositories/{repo_id}/verifications/{r.json()['id']}", headers=headers).json()
    assert run["status"] == "BLOCKED"
    assert "hash" in run["error_detail"].lower()


def test_patch_generation_skips_symlinked_manifest(tmp_path, monkeypatch):
    c = TestClient(app)
    headers, _ = _auth(c, email="sbxpatch@example.com")
    repo_dir = tmp_path / "repo2"
    repo_dir.mkdir()
    (repo_dir / "requirements.txt").write_text("requests==2.31.0\n", encoding="utf-8")
    outside = tmp_path / "outside_req.txt"
    outside.write_text("requests==2.31.0\n", encoding="utf-8")
    try:
        (repo_dir / "requirements.txt").symlink_to(outside)
    except OSError:
        # Windows without symlink privilege: simulate the predicate instead so
        # the refusal path is still exercised deterministically.
        from pathlib import Path as _P

        _orig = _P.is_symlink
        monkeypatch.setattr(_P, "is_symlink", lambda self: _orig(self) or self.name == "requirements.txt")
    r = c.post("/api/repositories", json={"name": "r2", "path": str(repo_dir)}, headers=headers)
    repo_id = r.json()["id"]

    from core.db import db_session
    from core.models import Finding

    now = datetime.now(timezone.utc)
    with db_session() as session:
        session.add(Finding(
            id="fnd-sbx2", repository_id=repo_id, finding_key="sbx2-finding",
            category="OUTDATED_DEPENDENCY", title="Outdated dependency: requests",
            description="fixture", affected_component="requests", ecosystem="pypi",
            installed_version="2.31.0", target_version="2.32.3", severity="HIGH", confidence="HIGH",
            evidence_json=[], source_files_json=["requirements.txt"], explanation="",
            recommended_action="Update requests.", verification_status="NOT_RUN", status="OPEN",
            advisory_ids_json=[], tags_json=[], latest_scan_id=None, raw_json={},
            first_detected_at=now, last_detected_at=now,
        ))
    plan = c.post(f"/api/repositories/{repo_id}/findings/sbx2-finding/repair-plans", json={}, headers=headers).json()
    resp = c.post(f"/api/repositories/{repo_id}/repair-plans/{plan['id']}/candidate-patches", headers=headers)
    assert resp.status_code == 422
    assert outside.read_text(encoding="utf-8") == "requests==2.31.0\n"
