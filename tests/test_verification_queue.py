import hashlib
import threading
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
    import uuid

    repo_dir = tmp_path / f"repo-{uuid.uuid4().hex[:8]}"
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


def _queued_run(c, headers, tmp_path):
    repo_id, _repo_dir = _setup(c, headers, tmp_path)
    run = c.post(
        f"/api/repositories/{repo_id}/candidate-patches/cp-vq/verifications",
        json={"check_name": "python_compile", "mode": "patched"}, headers=headers,
    ).json()
    return repo_id, run


def test_cancel_queued_run_and_refuse_running(tmp_path, monkeypatch):
    _local_backend(monkeypatch)
    c = TestClient(app)
    headers, _ = _auth(c, email="vq-cancel@example.com")
    repo_id, run = _queued_run(c, headers, tmp_path)

    r = c.post(f"/api/repositories/{repo_id}/verifications/{run['id']}/cancel", headers=headers)
    assert r.status_code == 200, r.text
    assert r.json()["status"] == "CANCELLED"
    # Cancelled runs are never claimed.
    from core.verification import claim_next_verification
    assert claim_next_verification("worker-x") is None

    # A claimed (RUNNING) run cannot be cancelled in place.
    run2 = c.post(
        f"/api/repositories/{repo_id}/candidate-patches/cp-vq/verifications",
        json={"check_name": "python_compile", "mode": "patched"}, headers=headers,
    ).json()
    claimed = claim_next_verification("worker-run")
    assert claimed is not None and claimed["id"] == run2["id"]
    r = c.post(f"/api/repositories/{repo_id}/verifications/{run2['id']}/cancel", headers=headers)
    assert r.status_code == 409
    assert "lease" in r.json()["detail"].lower() or "timeout" in r.json()["detail"].lower()


def test_cancel_owner_scope_and_not_found(tmp_path, monkeypatch):
    _local_backend(monkeypatch)
    c = TestClient(app)
    headers, _ = _auth(c, email="vq-cancel-owner@example.com")
    repo_id, run = _queued_run(c, headers, tmp_path)
    other, _ = _auth(c, email="vq-cancel-other@example.com")
    assert c.post(f"/api/repositories/{repo_id}/verifications/{run['id']}/cancel", headers=other).status_code == 404
    assert c.post(f"/api/repositories/{repo_id}/verifications/ver-missing/cancel", headers=headers).status_code == 404


def test_concurrent_workers_claim_single_job(tmp_path, monkeypatch):
    _local_backend(monkeypatch)
    c = TestClient(app)
    headers, _ = _auth(c, email="vq-concurrent@example.com")
    repo_id, run = _queued_run(c, headers, tmp_path)

    from core.verification_worker import VerificationWorker

    results = {}

    def execute(worker):
        results[worker.worker_id] = worker.run_once()

    workers = [VerificationWorker(), VerificationWorker()]
    threads = [threading.Thread(target=execute, args=(w,)) for w in workers]
    for t in threads:
        t.start()
    for t in threads:
        t.join(timeout=120)
    assert sorted(results.values()) == [False, True]
    final = c.get(f"/api/repositories/{repo_id}/verifications/{run['id']}", headers=headers).json()
    assert final["status"] == "PASSED"
    winners = [wid for wid, won in results.items() if won]
    assert final["worker_id"] == winners[0]


def test_worker_restart_recovers_claimed_run(tmp_path, monkeypatch):
    _local_backend(monkeypatch)
    c = TestClient(app)
    headers, _ = _auth(c, email="vq-restart@example.com")
    repo_id, run = _queued_run(c, headers, tmp_path)

    from core.db import db_session
    from core.models import VerificationRun
    from core.verification import claim_next_verification, recover_stale_verifications
    from core.verification_worker import VerificationWorker

    claimed = claim_next_verification("worker-crashed-before-restart")
    assert claimed is not None
    with db_session() as session:
        rec = session.get(VerificationRun, run["id"])
        rec.lease_expires_at = datetime.now(timezone.utc) - timedelta(minutes=1)
    assert recover_stale_verifications() == 1
    restarted = VerificationWorker()
    assert restarted.run_once() is True
    final = c.get(f"/api/repositories/{repo_id}/verifications/{run['id']}", headers=headers).json()
    assert final["status"] == "PASSED"
    assert final["attempt_count"] == 2


def test_resource_exhaustion_blocks(tmp_path, monkeypatch):
    _local_backend(monkeypatch)
    import core.verification as v

    monkeypatch.setattr(v, "MAX_COPY_FILES", 1)
    c = TestClient(app)
    headers, _ = _auth(c, email="vq-resource@example.com")
    repo_id, repo_dir = _setup(c, headers, tmp_path)
    (repo_dir / "extra1.py").write_text("a=1\n", encoding="utf-8")
    (repo_dir / "extra2.py").write_text("b=2\n", encoding="utf-8")
    resp = c.post(f"/api/repositories/{repo_id}/candidate-patches/cp-vq/verifications", json={"check_name": "python_compile", "mode": "patched"}, headers=headers)
    run = c.get(f"/api/repositories/{repo_id}/verifications/{resp.json()['id']}", headers=headers).json()
    from core.verification_worker import get_verification_worker
    get_verification_worker().drain(max_jobs=1)
    run = c.get(f"/api/repositories/{repo_id}/verifications/{resp.json()['id']}", headers=headers).json()
    assert run["status"] == "BLOCKED"
    assert "limit" in run["error_detail"]


def test_lease_renewal_only_by_owner(tmp_path, monkeypatch):
    _local_backend(monkeypatch)
    c = TestClient(app)
    headers, _ = _auth(c, email="vq-heartbeat@example.com")
    _repo_id, _run = _queued_run(c, headers, tmp_path)

    from core.db import db_session
    from core.models import VerificationRun
    from core.verification import claim_next_verification, heartbeat_verification

    claimed = claim_next_verification("worker-hb")
    assert claimed is not None
    with db_session() as session:
        first_lease = session.get(VerificationRun, claimed["id"]).lease_expires_at
    assert heartbeat_verification(claimed["id"], "worker-hb") is True
    with db_session() as session:
        renewed_lease = session.get(VerificationRun, claimed["id"]).lease_expires_at
    assert renewed_lease >= first_lease
    assert heartbeat_verification(claimed["id"], "worker-other") is False


def test_worker_loop_survives_database_interruption(monkeypatch):
    import core.verification_worker as vw

    calls = {"n": 0}

    def flaky_claim(worker_id, **kwargs):
        calls["n"] += 1
        if calls["n"] == 1:
            raise RuntimeError("database is locked")
        return None

    monkeypatch.setattr(vw, "claim_next_verification", flaky_claim)
    monkeypatch.setattr(vw, "recover_stale_verifications", lambda **kwargs: 0)
    worker = vw.VerificationWorker()
    worker.start()
    try:
        import time
        deadline = time.time() + 15
        while calls["n"] < 2 and time.time() < deadline:
            time.sleep(0.2)
    finally:
        worker.stop()
    assert calls["n"] >= 2
    assert worker.health()["stopped"] is True
