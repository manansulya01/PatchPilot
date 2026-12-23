import threading
from concurrent.futures import ThreadPoolExecutor

import pytest
from fastapi.testclient import TestClient

from app import app

client = TestClient(app)


def _auth(client, email="rate@example.com", password="password123"):
    r = client.post("/api/auth/register", json={"email": email, "password": password})
    if r.status_code == 400 and "already registered" in r.text.lower():
        r = client.post("/api/auth/login", json={"email": email, "password": password})
    data = r.json()
    return {"Authorization": f"Bearer {data['token']}"}, data["user"]


def _backend(monkeypatch, backend):
    from core.config import reset_settings_cache

    monkeypatch.setenv("PATCHPILOT_RATE_LIMIT_BACKEND", backend)
    reset_settings_cache()
    return reset_settings_cache


def test_database_backend_enforces(monkeypatch):
    restore = _backend(monkeypatch, "database")
    try:
        import core.rate_limit as rl

        # Freeze the fixed window so a minute boundary cannot reset the count
        # mid-test; enforcement itself is unchanged.
        monkeypatch.setattr(rl.time, "time", lambda: 1_800_000_030.0)
        for _ in range(3):
            assert rl.check_limit("unit:db", 60, 3)["allowed"] is True
        with pytest.raises(rl.RateLimitExceeded) as excinfo:
            rl.check_limit("unit:db", 60, 3)
        assert excinfo.value.retry_after_seconds >= 1
        assert excinfo.value.limit == 3
    finally:
        restore()


def test_memory_backend_enforces(monkeypatch):
    restore = _backend(monkeypatch, "memory")
    try:
        from core.rate_limit import RateLimitExceeded, check_limit

        for _ in range(2):
            assert check_limit("unit:mem", 60, 2)["allowed"] is True
        with pytest.raises(RateLimitExceeded):
            check_limit("unit:mem", 60, 2)
    finally:
        restore()


def test_backend_failure_falls_back_to_memory_not_disabled(monkeypatch):
    restore = _backend(monkeypatch, "database")
    try:
        import core.rate_limit as rl

        def boom(key, window_start, db_path=None):
            raise RuntimeError("db down")

        monkeypatch.setattr(rl, "_increment_counter", boom)
        for _ in range(2):
            assert rl.check_limit("unit:fallback", 60, 2)["allowed"] is True
        with pytest.raises(rl.RateLimitExceeded):
            rl.check_limit("unit:fallback", 60, 2)
    finally:
        restore()


def test_window_rollover_allows_again(monkeypatch):
    restore = _backend(monkeypatch, "database")
    try:
        import core.rate_limit as rl

        clock = {"now": 1_800_000_000.0}
        monkeypatch.setattr(rl.time, "time", lambda: clock["now"])
        for _ in range(2):
            assert rl.check_limit("unit:window", 60, 2)["allowed"] is True
        with pytest.raises(rl.RateLimitExceeded):
            rl.check_limit("unit:window", 60, 2)
        clock["now"] += 61
        assert rl.check_limit("unit:window", 60, 2)["allowed"] is True
    finally:
        restore()


def test_concurrent_increments_respected(monkeypatch):
    restore = _backend(monkeypatch, "database")
    try:
        from core.db import init_db

        init_db()  # production initializes once at startup; avoid a test-only DDL race
        from core.rate_limit import RateLimitExceeded, check_limit

        allowed = []
        denied = []
        lock = threading.Lock()

        def attempt(i):
            try:
                check_limit("unit:concurrent", 60, 3)
                with lock:
                    allowed.append(i)
            except RateLimitExceeded:
                with lock:
                    denied.append(i)

        with ThreadPoolExecutor(max_workers=10) as pool:
            list(pool.map(attempt, range(10)))
        assert len(allowed) == 3, (allowed, denied)
        assert len(denied) == 7
    finally:
        restore()


def test_active_scan_cap_returns_429(tmp_path):
    from datetime import datetime, timezone

    from core.db import db_session
    from core.models import Scan

    headers, user = _auth(client)
    repo_dir = tmp_path / "repo"
    repo_dir.mkdir()
    (repo_dir / "requirements.txt").write_text("requests==2.31.0\n", encoding="utf-8")
    repo_id = client.post("/api/repositories", json={"name": "r", "path": str(repo_dir)}, headers=headers).json()["id"]

    now = datetime.now(timezone.utc)
    with db_session() as session:
        for i in range(3):
            session.add(Scan(id=f"scan-cap-{i}", repository_id=repo_id, requested_by_user_id=user["id"], status="QUEUED", started_at=now, updated_at=now, params_json={}, inventory_json={}, findings_summary_json={}))
    r = client.post(f"/api/repositories/{repo_id}/scans", json={"check_updates": False}, headers=headers)
    assert r.status_code == 429
    assert "queued or running" in r.json()["detail"]


def test_active_verification_cap_returns_429(tmp_path):
    from datetime import datetime, timezone

    from core.db import db_session
    from core.models import CandidatePatch, Finding, VerificationRun

    headers, user = _auth(client)
    repo_dir = tmp_path / "repo"
    repo_dir.mkdir()
    (repo_dir / "requirements.txt").write_text("requests==2.31.0\n", encoding="utf-8")
    repo_id = client.post("/api/repositories", json={"name": "r", "path": str(repo_dir)}, headers=headers).json()["id"]

    now = datetime.now(timezone.utc)
    with db_session() as session:
        session.add(Finding(
            id="fnd-cap", repository_id=repo_id, finding_key="cap-finding",
            category="OUTDATED_DEPENDENCY", title="t", description="d", affected_component="requests",
            installed_version="2.31.0", target_version="2.32.3", severity="HIGH", confidence="HIGH",
            evidence_json=[], source_files_json=["requirements.txt"], explanation="", recommended_action="",
            verification_status="NOT_RUN", status="OPEN", advisory_ids_json=[], tags_json=[], raw_json={},
            first_detected_at=now, last_detected_at=now,
        ))
    plan = client.post(f"/api/repositories/{repo_id}/findings/cap-finding/repair-plans", json={}, headers=headers).json()
    with db_session() as session:
        session.add(CandidatePatch(
            id="cp-cap", repository_id=repo_id, repair_plan_id=plan["id"], finding_id="fnd-cap",
            finding_key="cap-finding", status="GENERATED", component="requests",
            installed_version="2.31.0", target_version="2.32.3", patch_text="x", patch_sha256="0" * 64,
            changed_files_json=[], validation_json={}, created_at=now, metadata_json={},
        ))
        for i in range(5):
            session.add(VerificationRun(
                id=f"ver-cap-{i}", repository_id=repo_id, candidate_patch_id="cp-cap",
                finding_key="cap-finding", check_name="pytest", mode="patched", status="QUEUED",
                runner_kind="not_run", isolation_level="none", patch_sha256="0" * 64, command_json=[],
                stdout_text="", stderr_text="", error_detail="", environment_json={}, created_at=now, metadata_json={},
            ))
    r = client.post(f"/api/repositories/{repo_id}/candidate-patches/cp-cap/verifications", json={"check_name": "pytest", "mode": "patched"}, headers=headers)
    assert r.status_code == 429


def test_webhook_rate_limit(monkeypatch):
    import core.rate_limit as _rl
    # Freeze the fixed window so a boundary cannot reset counters mid-test
    # (window rollover itself is covered by test_window_rollover_allows_again).
    monkeypatch.setattr(_rl.time, "time", lambda: 1_800_000_030.0)

    import hashlib
    import hmac
    import json

    from core.config import reset_settings_cache

    monkeypatch.setenv("PATCHPILOT_GITHUB_WEBHOOK_SECRET", "testsecret")
    monkeypatch.setenv("PATCHPILOT_WEBHOOK_RATE_LIMIT_PER_MINUTE", "1")
    reset_settings_cache()
    try:
        raw = json.dumps({"action": "ping"}).encode()
        sig = "sha256=" + hmac.new(b"testsecret", raw, hashlib.sha256).hexdigest()

        def post(delivery):
            return client.post("/api/webhooks/github", content=raw, headers={
                "X-GitHub-Event": "ping", "X-GitHub-Delivery": delivery,
                "X-Hub-Signature-256": sig, "Content-Type": "application/json",
            })

        assert post("d-limit-1").status_code == 200
        assert post("d-limit-2").status_code == 429
    finally:
        monkeypatch.delenv("PATCHPILOT_WEBHOOK_RATE_LIMIT_PER_MINUTE", raising=False)
        reset_settings_cache()


def test_analyze_per_user_limit(monkeypatch):
    import core.rate_limit as _rl
    # Freeze the fixed window so a boundary cannot reset counters mid-test
    # (window rollover itself is covered by test_window_rollover_allows_again).
    monkeypatch.setattr(_rl.time, "time", lambda: 1_800_000_030.0)

    from types import SimpleNamespace

    from core.config import reset_settings_cache

    monkeypatch.setenv("PATCHPILOT_AI_RATE_LIMIT_PER_MINUTE", "2")
    reset_settings_cache()
    try:
        headers, _ = _auth(client, "ai-limit@example.com")

        from app import _config, _config_lock

        with _config_lock:
            _config["base_url"] = "https://limit.example.ai/v1"
            _config["model"] = "limit-model"

        class FakeOpenAI:
            def __init__(self, **kwargs):
                self.chat = SimpleNamespace(completions=SimpleNamespace(create=lambda **request: SimpleNamespace(
                    model=request["model"],
                    choices=[SimpleNamespace(message=SimpleNamespace(content='{"root_cause":"x","patch":"","regression_test":"","assumptions":[],"risks":[],"next_steps":[]}'))],
                )))

        monkeypatch.setattr("app.OpenAI", FakeOpenAI)
        payload = {"description": "A sufficiently detailed bug report.", "code": "print(1)", "mode": "live", "challenge": False}
        assert client.post("/api/analyze", json=payload, headers=headers).status_code == 200
        assert client.post("/api/analyze", json=payload, headers=headers).status_code == 200
        third = client.post("/api/analyze", json=payload, headers=headers)
        assert third.status_code == 429
        assert "Retry after" in third.json()["detail"]
    finally:
        monkeypatch.delenv("PATCHPILOT_AI_RATE_LIMIT_PER_MINUTE", raising=False)
        reset_settings_cache()
