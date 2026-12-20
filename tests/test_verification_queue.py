import hashlib
from datetime import datetime, timedelta, timezone

from fastapi.testclient import TestClient

from app import app


def _auth(client, email="vq@example.com", password="password123"):
    r = client.post("/api/auth/register", json={"email": email, "password": password})
    if r.status_code == 400 and "already registered" in r.text.lower():
        r = client.post("/api/auth/login", json={"email": email, "password": password})
    data = r.json()
    return {"Authorization": f"Bearer {data['token']}"}, data["user"]


def _setup(c, headers, tmp_path):
    repo_dir = tmp_path / "repo"
    repo_dir.mkdir()
    (repo_dir / "app.py").write_text("x = 1\n", encoding="utf-8")
    (repo_dir / "requirements.txt").write_text("requests==2.31.0\n", encoding="utf-8")
    repo_id = c.post("/api/repositories", json={"name": "r", "path": str(repo_dir)}, headers=headers).json()["id"]

    from core.db import db_session
    from core.models import CandidatePatch, Finding

    now = datetime.now(timezone.utc)
    with db_session() as session:
        session.add(Finding(
            id="fnd-vq", repository_id=repo_id, finding_key="vq-finding",
            category="OUTDATED_DEPENDENCY", title="Outdated dependency: requests",
            description="fixture", affected_component="requests", ecosystem="pypi",
            installed_version="2.31.0", target_version="2.32.3", severity="HIGH", confidence="HIGH",
            evidence_json=[], source_files_json=["requirements.txt"], explanation="",
            recommended_action="Update requests.", verification_status="NOT_RUN", status="OPEN",
            advisory_ids_json=[], tags_json=[], latest_scan_id=None, raw_json={},
            first_detected_at=now, last_detected_at=now,
        ))
    plan = c.post(f"/api/repositories/{repo_id}/findings/vq-finding/repair-plans", json={}, headers=headers).json()
    patch_text = "--- a/requirements.txt\n+++ b/requirements.txt\n@@ -1 +1 @@\n-requests==2.31.0\n+requests==2.32.3\n"
    with db_session() as session:
        session.add(CandidatePatch(
            id="cp-vq", repository_id=repo_id, repair_plan_id=plan["id"],
            finding_id="fnd-vq", finding_key="vq-finding", investigation_id=None,
            status="GENERATED", component="requests", installed_version="2.31.0", target_version="2.32.3",
            patch_text=patch_text, patch_sha256=hashlib.sha256(patch_text.encode()).hexdigest(),
            changed_files_json=["requirements.txt"], base_commit_sha=None, validation_json={},
            created_by_user_id=None, created_at=now, metadata_json={},
        ))
    return repo_id, repo_dir


def _local_backend(monkeypatch):
    monkeypatch.setenv("PATCHPILOT_VERIFICATION_BACKEND", "local")
    monkeypatch.setenv("PATCHPILOT_ALLOW_LOCAL_VERIFICATION", "true")


def test_api_enqueues_without_executing(tmp_path, monkeypatch):
    _local_backend(monkeypatch)
    c = TestClient(app)
    headers, _ = _auth(c)
    repo_id, _repo_dir = _setup(c, headers, tmp_path)
    r = c.post(
        f"/api/repositories/{repo_id}/candidate-patches/cp-vq/verifications",
        json={"check_name": "python_compile", "mode": "patched"}, headers=headers,
    )
    assert r.status_code == 202, r.text
    body = r.json()
    assert body["status"] == "QUEUED"
    assert body["executed"] is False
    assert body["completed_at"] is None
    # Nothing executed yet: still QUEUED until a worker claims it.
    fetched = c.get(f"/api/repositories/{repo_id}/verifications/{body['id']}", headers=headers).json()
    assert fetched["status"] == "QUEUED"


def test_claim_is_atomic_single_winner(tmp_path, monkeypatch):
    _local_backend(monkeypatch)
    c = TestClient(app)
    headers, _ = _auth(c)
    repo_id, _repo_dir = _setup(c, headers, tmp_path)
    run = c.post(
        f"/api/repositories/{repo_id}/candidate-patches/cp-vq/verifications",
        json={"check_name": "python_compile", "mode": "patched"}, headers=headers,
    ).json()

    from core.verification import claim_next_verification

    first = claim_next_verification("worker-a")
    second = claim_next_verification("worker-b")
    assert first is not None and first["id"] == run["id"]
    assert first["status"] == "RUNNING"
    assert first["worker_id"] == "worker-a"
    assert first["attempt_count"] == 1
    assert second is None


def test_expired_lease_is_recovered_and_retried(tmp_path, monkeypatch):
    _local_backend(monkeypatch)
    c = TestClient(app)
    headers, _ = _auth(c)
    repo_id, _repo_dir = _setup(c, headers, tmp_path)
    run = c.post(
        f"/api/repositories/{repo_id}/candidate-patches/cp-vq/verifications",
        json={"check_name": "python_compile", "mode": "patched"}, headers=headers,
    ).json()

    from core.db import db_session
    from core.models import VerificationRun
    from core.verification import claim_next_verification, recover_stale_verifications

    claimed = claim_next_verification("worker-crashed")
    assert claimed is not None
    # Simulate a crashed worker: lease in the past, heartbeat stale.
    with db_session() as session:
        rec = session.get(VerificationRun, run["id"])
        rec.lease_expires_at = datetime.now(timezone.utc) - timedelta(minutes=5)
        rec.heartbeat_at = datetime.now(timezone.utc) - timedelta(minutes=5)

    recovered = recover_stale_verifications()
    assert recovered == 1
    with db_session() as session:
        rec = session.get(VerificationRun, run["id"])
        assert rec.status == "QUEUED"
        assert rec.worker_id is None

    reclaimed = claim_next_verification("worker-recovery")
    assert reclaimed is not None and reclaimed["id"] == run["id"]
    assert reclaimed["attempt_count"] == 2
    assert reclaimed["worker_id"] == "worker-recovery"


def test_exhausted_lease_marks_error(tmp_path, monkeypatch):
    _local_backend(monkeypatch)
    c = TestClient(app)
    headers, _ = _auth(c)
    repo_id, _repo_dir = _setup(c, headers, tmp_path)
    run = c.post(
        f"/api/repositories/{repo_id}/candidate-patches/cp-vq/verifications",
        json={"check_name": "python_compile", "mode": "patched"}, headers=headers,
    ).json()

    from core.db import db_session
    from core.models import VerificationRun
    from core.verification import claim_next_verification, recover_stale_verifications

    claim_next_verification("worker-doomed")
    with db_session() as session:
        rec = session.get(VerificationRun, run["id"])
        rec.lease_expires_at = datetime.now(timezone.utc) - timedelta(minutes=5)
        rec.attempt_count = 3
        rec.max_attempts = 3

    assert recover_stale_verifications() == 1
    with db_session() as session:
        rec = session.get(VerificationRun, run["id"])
        assert rec.status == "ERROR"
        assert rec.completed_at is not None
        assert "exhausted" in rec.error_detail


def test_worker_executes_and_completion_is_idempotent(tmp_path, monkeypatch):
    _local_backend(monkeypatch)
    c = TestClient(app)
    headers, _ = _auth(c)
    repo_id, _repo_dir = _setup(c, headers, tmp_path)
    run = c.post(
        f"/api/repositories/{repo_id}/candidate-patches/cp-vq/verifications",
        json={"check_name": "python_compile", "mode": "patched"}, headers=headers,
    ).json()

    from core.verification import _finish_run
    from core.verification_worker import get_verification_worker

    worker = get_verification_worker()
    assert worker.run_once() is True
    completed = c.get(f"/api/repositories/{repo_id}/verifications/{run['id']}", headers=headers).json()
    assert completed["status"] == "PASSED"
    assert completed["worker_id"] == worker.worker_id
    assert completed["lease_expires_at"] is None

    # Late duplicate completion must not overwrite the terminal result.
    again = _finish_run(run["id"], {"status": "FAILED", "stdout": "late duplicate", "exit_code": 1})
    assert again["status"] == "PASSED"
    assert "late duplicate" not in again["stdout"]

    # Queue is empty now.
    assert worker.run_once() is False


def test_worker_health_endpoint(tmp_path):
    c = TestClient(app)
    assert c.get("/api/workers/verification/health").status_code == 401
    headers, _ = _auth(c)
    r = c.get("/api/workers/verification/health", headers=headers)
    assert r.status_code == 200
    data = r.json()
    assert "worker_id" in data and "alive" in data
    assert data["queued_default"] is True
