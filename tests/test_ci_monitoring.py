import hashlib
import hmac
import io
import json
import zipfile
from datetime import datetime, timezone

import httpx
from fastapi.testclient import TestClient

from app import app


def _auth(client, email="ci@example.com", password="password123"):
    r = client.post("/api/auth/register", json={"email": email, "password": password})
    if r.status_code == 400 and "already registered" in r.text.lower():
        r = client.post("/api/auth/login", json={"email": email, "password": password})
    data = r.json()
    return {"Authorization": f"Bearer {data['token']}"}, data["user"]


def _signed(c, payload, delivery_id, event, secret="testsecret"):
    raw = json.dumps(payload).encode()
    sig = "sha256=" + hmac.new(secret.encode(), raw, hashlib.sha256).hexdigest()
    return c.post("/api/webhooks/github", content=raw, headers={
        "X-GitHub-Event": event,
        "X-GitHub-Delivery": delivery_id,
        "X-Hub-Signature-256": sig,
        "Content-Type": "application/json",
    })


def _repo_with_link(c, headers, user, tmp_path, *, gh_id, full_name):
    repo_dir = tmp_path / f"repo-{gh_id}"
    repo_dir.mkdir()
    (repo_dir / "requirements.txt").write_text("requests==2.31.0\n", encoding="utf-8")
    repo_id = c.post("/api/repositories", json={"name": f"r{gh_id}", "path": str(repo_dir)}, headers=headers).json()["id"]
    from core.github_store import create_or_update_connection, link_local_repository, upsert_repo_link

    conn = create_or_update_connection(user_id=user["id"], provider="pat", github_login="octocat", access_token="ghp_fake", status="active")
    link = upsert_repo_link(conn["id"], user["id"], {
        "id": gh_id, "name": full_name.split("/")[-1], "full_name": full_name,
        "default_branch": "main", "clone_url": f"https://github.com/{full_name}.git",
        "owner": {"login": full_name.split("/")[0]},
    })
    link_local_repository(link["id"], user["id"], repo_id)
    return repo_id


def _workflow_payload(run_id, gh_id, full_name, conclusion="failure", attempt=1):
    return {
        "action": "completed",
        "workflow_run": {
            "id": run_id, "run_attempt": attempt, "name": "Tests",
            "head_branch": "main", "head_sha": f"sha{run_id}", "conclusion": conclusion,
            "html_url": f"https://github.com/{full_name}/actions/runs/{run_id}",
        },
        "workflow": {"name": "Tests"},
        "repository": {"id": gh_id, "full_name": full_name},
    }


def test_workflow_run_failure_ingested_deduped_and_owner_scoped(tmp_path, monkeypatch):
    monkeypatch.setenv("PATCHPILOT_GITHUB_WEBHOOK_SECRET", "testsecret")
    from core.config import reset_settings_cache
    reset_settings_cache()
    c = TestClient(app)
    headers, user = _auth(c)
    repo_id = _repo_with_link(c, headers, user, tmp_path, gh_id=9001, full_name="octocat/ci-repo")

    payload = _workflow_payload(123456, 9001, "octocat/ci-repo")
    r = _signed(c, payload, "d-ci-1", "workflow_run")
    assert r.status_code == 200, r.text
    items = c.get(f"/api/repositories/{repo_id}/ci-failures", headers=headers).json()
    assert items["total"] == 1
    rec = items["items"][0]
    assert rec["conclusion"] == "failure"
    assert rec["workflow_name"] == "Tests"
    assert rec["classification_basis"] == "inferred"
    assert rec["logs_fetched"] is False

    # Redelivery of the same run/attempt is deduplicated.
    assert _signed(c, payload, "d-ci-2", "workflow_run").status_code == 200
    assert c.get(f"/api/repositories/{repo_id}/ci-failures", headers=headers).json()["total"] == 1

    # A new attempt is a distinct record.
    _signed(c, _workflow_payload(123456, 9001, "octocat/ci-repo", attempt=2), "d-ci-2b", "workflow_run")
    assert c.get(f"/api/repositories/{repo_id}/ci-failures", headers=headers).json()["total"] == 2

    # Successful runs are not failures.
    _signed(c, _workflow_payload(123457, 9001, "octocat/ci-repo", conclusion="success"), "d-ci-3", "workflow_run")
    assert c.get(f"/api/repositories/{repo_id}/ci-failures", headers=headers).json()["total"] == 2

    # CI ingestion never mutates the repository (no scans queued).
    assert c.get(f"/api/repositories/{repo_id}/scans", headers=headers).json()["items"] == []

    other_headers, _ = _auth(c, "ci-other@example.com")
    assert c.get(f"/api/repositories/{repo_id}/ci-failures", headers=other_headers).status_code == 404
    assert c.get(f"/api/repositories/{repo_id}/ci-failures/{rec['id']}", headers=other_headers).status_code == 404


def test_classification_and_redaction():
    from core.ci_monitoring import classify_log, redact_log_text

    assert classify_log("FAILED tests/test_x.py::test_y - AssertionError")[0] == "TEST_FAILURE"
    assert classify_log("ModuleNotFoundError: No module named 'x'")[0] == "IMPORT_ERROR"
    assert classify_log("npm ERR! ERESOLVE unable to resolve dependency tree")[0] == "DEPENDENCY_RESOLUTION"
    assert classify_log("error TS2322: Type 'string' is not assignable")[0] == "LINT_OR_TYPE"
    assert classify_log("Timeout of 120000ms exceeded")[0] == "TIMEOUT"
    assert classify_log("")[0] == "UNKNOWN"

    raw = (
        "token=ghp_abcdefghijklmnopqrstuvwxyz0123456789\n"
        "Authorization: Bearer abcdefghijklmnopqrstuvwxyz\n"
        "password=hunter2\n"
        "clone https://user:pass@github.com/x/y.git\n"
    )
    redacted, changed = redact_log_text(raw)
    assert changed is True
    assert "ghp_abcdefghijklmnopqrstuvwxyz0123456789" not in redacted
    assert "hunter2" not in redacted
    assert "abcdefghijklmnopqrstuvwxyz" not in redacted
    assert "user:pass@" not in redacted


def test_log_fetch_is_bounded_redacted_and_correlated(tmp_path, monkeypatch):
    monkeypatch.setenv("PATCHPILOT_GITHUB_WEBHOOK_SECRET", "testsecret")
    from core.config import reset_settings_cache
    reset_settings_cache()
    c = TestClient(app)
    headers, user = _auth(c, "ci-logs@example.com")
    repo_id = _repo_with_link(c, headers, user, tmp_path, gh_id=9002, full_name="octocat/ci-logs")

    from core.db import db_session
    from core.models import Finding

    now = datetime.now(timezone.utc)
    with db_session() as session:
        session.add(Finding(
            id="fnd-ci", repository_id=repo_id, finding_key="ci-finding",
            category="OUTDATED_DEPENDENCY", title="Outdated dependency: requests",
            description="d", affected_component="requests", installed_version="2.31.0",
            target_version="2.32.3", severity="HIGH", confidence="HIGH", evidence_json=[],
            source_files_json=["requirements.txt"], explanation="", recommended_action="",
            verification_status="NOT_RUN", status="OPEN", advisory_ids_json=[], tags_json=[],
            raw_json={}, first_detected_at=now, last_detected_at=now,
        ))

    _signed(c, _workflow_payload(777, 9002, "octocat/ci-logs"), "d-ci-logs", "workflow_run")
    failure = c.get(f"/api/repositories/{repo_id}/ci-failures", headers=headers).json()["items"][0]

    log_text = "FAILED tests/test_req.py::test_update\nAssertionError: requests mismatch\nTOKEN=ghp_zzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzz\n"
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive:
        archive.writestr("jobs/1_Test/step.log", log_text)

    def handler(request):
        assert "/repos/octocat/ci-logs/actions/runs/777/logs" in str(request.url)
        return httpx.Response(200, content=buffer.getvalue(), headers={"Content-Type": "application/zip"})

    from core.ci_monitoring import attach_logs_to_failure

    record = attach_logs_to_failure(repo_id, failure["id"], user["id"], transport=httpx.MockTransport(handler))
    assert record is not None
    assert record["logs_fetched"] is True
    assert record["log_redacted"] is True
    assert "ghp_zzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzz" not in record["log_excerpt"]
    assert record["classification"] == "TEST_FAILURE"
    assert "ci-finding" in record["related_finding_keys"]
    assert record["correlation_basis"] == "component_mention_in_log"
    assert len(record["log_excerpt"]) <= 8000


def test_fetch_run_logs_rejects_http_error():
    from core.ci_monitoring import fetch_run_logs

    def handler(request):
        return httpx.Response(403, json={"message": "forbidden"})

    result = fetch_run_logs("o/r", "1", "tok", transport=httpx.MockTransport(handler))
    assert result["ok"] is False
    assert "403" in result["error"]


def test_regression_history_groups_recurring_failures(tmp_path, monkeypatch):
    monkeypatch.setenv("PATCHPILOT_GITHUB_WEBHOOK_SECRET", "testsecret")
    from core.config import reset_settings_cache
    reset_settings_cache()
    c = TestClient(app)
    headers, user = _auth(c, "ci-history@example.com")
    repo_id = _repo_with_link(c, headers, user, tmp_path, gh_id=9003, full_name="octocat/ci-history")

    for i in range(2):
        _signed(c, _workflow_payload(1000 + i, 9003, "octocat/ci-history"), f"d-ci-hist-{i}", "workflow_run")
    r = c.get(f"/api/repositories/{repo_id}/ci-regressions", headers=headers)
    assert r.status_code == 200, r.text
    data = r.json()
    assert data["total_failures"] == 2
    assert data["workflows"][0]["workflow_name"] == "Tests"
    assert data["workflows"][0]["recurring"] is True


def test_malformed_event_is_ignored(tmp_path, monkeypatch):
    monkeypatch.setenv("PATCHPILOT_GITHUB_WEBHOOK_SECRET", "testsecret")
    from core.config import reset_settings_cache
    reset_settings_cache()
    c = TestClient(app)
    headers, user = _auth(c, "ci-malformed@example.com")
    repo_id = _repo_with_link(c, headers, user, tmp_path, gh_id=9010, full_name="octocat/ci-malformed")

    # Missing workflow_run entirely, and a non-failure conclusion.
    r = _signed(c, {"action": "completed", "repository": {"id": 9010, "full_name": "octocat/ci-malformed"}}, "d-mal-1", "workflow_run")
    assert r.status_code == 200
    r = _signed(c, {"action": "requested", "workflow_run": {"id": 1, "conclusion": None}, "repository": {"id": 9010}}, "d-mal-2", "workflow_run")
    assert r.status_code == 200
    assert c.get(f"/api/repositories/{repo_id}/ci-failures", headers=headers).json()["total"] == 0


def test_invalid_signature_rejected_for_workflow_run(tmp_path, monkeypatch):
    monkeypatch.setenv("PATCHPILOT_GITHUB_WEBHOOK_SECRET", "testsecret")
    from core.config import reset_settings_cache
    reset_settings_cache()
    c = TestClient(app)
    raw = json.dumps(_workflow_payload(1, 9011, "octocat/x")).encode()
    r = c.post("/api/webhooks/github", content=raw, headers={
        "X-GitHub-Event": "workflow_run", "X-GitHub-Delivery": "d-bad-sig",
        "X-Hub-Signature-256": "sha256=deadbeef", "Content-Type": "application/json",
    })
    assert r.status_code == 401


def test_truncated_log_is_bounded(tmp_path):
    from core.ci_monitoring import fetch_run_logs

    big_log = ("x" * 500 + "\n") * 400  # ~200 KB
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive:
        archive.writestr("job/step.log", big_log)

    def handler(request):
        return httpx.Response(200, content=buffer.getvalue())

    result = fetch_run_logs("o/r", "9", "tok", transport=httpx.MockTransport(handler))
    assert result["ok"] is True
    assert len(result["log_text"]) <= 8000


def test_logs_endpoint_without_token_is_409(tmp_path):
    c = TestClient(app)
    headers, user = _auth(c, "ci-nologin@example.com")
    import tempfile
    from pathlib import Path as _Path
    repo_dir = _Path(tempfile.mkdtemp(prefix="pp-nolog-"))
    (repo_dir / "requirements.txt").write_text("requests==2.31.0\n", encoding="utf-8")
    repo_id = c.post("/api/repositories", json={"name": "r", "path": str(repo_dir)}, headers=headers).json()["id"]
    from core.db import db_session
    from core.ci_monitoring import _dict
    from core.models import CIFailure
    from datetime import datetime, timezone

    now = datetime.now(timezone.utc)
    with db_session() as session:
        session.add(CIFailure(
            id="ci-no-token", repository_id=repo_id, github_repo_id="9999",
            github_full_name="octocat/no-token", workflow_name="Tests", run_id="5",
            run_attempt=1, head_branch="main", head_sha="sha", conclusion="failure",
            html_url="https://x/5", status="RECORDED", classification="UNKNOWN",
            classification_basis="inferred", logs_fetched=False, log_excerpt="",
            log_redacted=False, related_finding_keys_json=[], created_at=now, metadata_json={},
        ))
    r = c.post(f"/api/repositories/{repo_id}/ci-failures/ci-no-token/logs", headers=headers)
    assert r.status_code == 409
    assert "token" in r.json()["detail"].lower()


def test_correlation_accuracy_positive_and_negative(tmp_path, monkeypatch):
    monkeypatch.setenv("PATCHPILOT_GITHUB_WEBHOOK_SECRET", "testsecret")
    from core.config import reset_settings_cache
    reset_settings_cache()
    c = TestClient(app)
    headers, user = _auth(c, "ci-corr@example.com")
    repo_id = _repo_with_link(c, headers, user, tmp_path, gh_id=9012, full_name="octocat/ci-corr")

    from core.db import db_session
    from core.models import Finding
    from datetime import datetime, timezone
    now = datetime.now(timezone.utc)
    with db_session() as session:
        session.add(Finding(
            id="fnd-corr", repository_id=repo_id, finding_key="corr-finding",
            category="OUTDATED_DEPENDENCY", title="t", description="d",
            affected_component="flask", installed_version="2.0.0", target_version="3.0.0",
            severity="HIGH", confidence="HIGH", evidence_json=[], source_files_json=[],
            explanation="", recommended_action="", verification_status="NOT_RUN", status="OPEN",
            advisory_ids_json=[], tags_json=[], raw_json={}, first_detected_at=now, last_detected_at=now,
        ))

    def ingest(run_id, delivery):
        _signed(c, _workflow_payload(run_id, 9012, "octocat/ci-corr"), delivery, "workflow_run")
        items = c.get(f"/api/repositories/{repo_id}/ci-failures", headers=headers).json()["items"]
        return next(i for i in items if i["run_id"] == str(run_id))

    def handler_for(log_text):
        buffer = io.BytesIO()
        with zipfile.ZipFile(buffer, "w") as archive:
            archive.writestr("job/step.log", log_text)
        return lambda request: httpx.Response(200, content=buffer.getvalue())

    positive = ingest(9001, "d-corr-1")
    from core.ci_monitoring import attach_logs_to_failure
    rec = attach_logs_to_failure(repo_id, positive["id"], user["id"], transport=httpx.MockTransport(handler_for("ImportError: cannot import flask\n")))
    assert rec["related_finding_keys"] == ["corr-finding"]
    assert rec["correlation_basis"] == "component_mention_in_log"
    assert rec["confidence"]["root_cause"] == "HYPOTHESIS"
    assert rec["evidence_levels"]["failure"] == "confirmed_github_fact"

    negative = ingest(9002, "d-corr-2")
    rec2 = attach_logs_to_failure(repo_id, negative["id"], user["id"], transport=httpx.MockTransport(handler_for("AssertionError: unrelated widget broke\n")))
    assert rec2["related_finding_keys"] == []
    assert rec2["confidence"]["correlation"] == "NONE"
    assert rec2["confidence"]["failure_exists"] == "CONFIRMED"
