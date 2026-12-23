from datetime import datetime, timezone

from fastapi.testclient import TestClient

from app import app


def _auth(client, email="pipe@example.com", password="password123"):
    r = client.post("/api/auth/register", json={"email": email, "password": password})
    if r.status_code == 400 and "already registered" in r.text.lower():
        r = client.post("/api/auth/login", json={"email": email, "password": password})
    data = r.json()
    return {"Authorization": f"Bearer {data['token']}"}, data["user"]


def _setup(c, headers, user, tmp_path):
    repo_dir = tmp_path / "repo"
    repo_dir.mkdir()
    (repo_dir / "requirements.txt").write_text("requests==2.31.0\n", encoding="utf-8")
    r = c.post("/api/repositories", json={"name": "r", "path": str(repo_dir)}, headers=headers)
    repo_id = r.json()["id"]
    from core.db import db_session
    from core.models import Finding

    now = datetime.now(timezone.utc)
    with db_session() as session:
        session.add(Finding(
            id="fnd-pipe", repository_id=repo_id, finding_key="pipe-finding",
            category="OUTDATED_DEPENDENCY", title="Outdated dependency: requests",
            description="fixture", affected_component="requests", ecosystem="pypi",
            installed_version="2.31.0", target_version="2.32.3", severity="HIGH", confidence="HIGH",
            evidence_json=[], source_files_json=["requirements.txt"], explanation="",
            recommended_action="Update requests.", verification_status="NOT_RUN", status="OPEN",
            advisory_ids_json=[], tags_json=[], latest_scan_id=None, raw_json={},
            first_detected_at=now, last_detected_at=now,
        ))
    from core.github_store import create_or_update_connection, link_local_repository, upsert_repo_link

    conn = create_or_update_connection(user_id=user["id"], provider="pat", github_login="octocat", access_token="ghp_fake", status="active")
    link = upsert_repo_link(conn["id"], user["id"], {"id": 556, "name": "hello", "full_name": "octocat/hello", "default_branch": "main", "clone_url": "https://github.com/octocat/hello.git", "owner": {"login": "octocat"}})
    link_local_repository(link["id"], user["id"], repo_id)
    return repo_id


def _pipeline(c, headers, repo_id):
    r = c.get(f"/api/repositories/{repo_id}/findings/pipe-finding/pipeline", headers=headers)
    assert r.status_code == 200, r.text
    return r.json()


def test_pipeline_progression(tmp_path):
    c = TestClient(app)
    headers, user = _auth(c)
    repo_id = _setup(c, headers, user, tmp_path)

    data = _pipeline(c, headers, repo_id)
    assert data["current_stage"] == "finding"
    assert any("investigation" in a.lower() for a in data["next_actions"])

    c.post(f"/api/repositories/{repo_id}/findings/pipe-finding/investigations", headers=headers)
    assert _pipeline(c, headers, repo_id)["current_stage"] == "investigation"

    plan = c.post(f"/api/repositories/{repo_id}/findings/pipe-finding/repair-plans", json={}, headers=headers).json()
    assert _pipeline(c, headers, repo_id)["current_stage"] == "repair_plan"

    patch = c.post(f"/api/repositories/{repo_id}/repair-plans/{plan['id']}/candidate-patches", headers=headers).json()
    assert _pipeline(c, headers, repo_id)["current_stage"] == "candidate_patch"

    from core.db import db_session
    from core.models import VerificationRun

    now = datetime.now(timezone.utc)
    with db_session() as session:
        session.add(VerificationRun(
            id="ver-pipe-1", repository_id=repo_id, candidate_patch_id=patch["id"],
            repair_plan_id=plan["id"], finding_key="pipe-finding", check_name="pytest",
            mode="patched", status="PASSED", runner_kind="local_copy_subprocess",
            isolation_level="temp_copy_process", patch_sha256=patch["patch_sha256"],
            command_json=["pytest"], exit_code=0, timed_out=False, stdout_text="1 passed",
            stderr_text="", stdout_truncated=False, stderr_truncated=False, error_detail="",
            duration_ms=10, started_at=now, completed_at=now, environment_json={},
            triggered_by_user_id=None, created_at=now, metadata_json={},
        ))
    data = _pipeline(c, headers, repo_id)
    assert data["current_stage"] == "verification"
    assert data["stages"]["verification"]["passed_patched"] is True

    c.post(f"/api/repositories/{repo_id}/candidate-patches/{patch['id']}/approvals", json={"decision": "APPROVED"}, headers=headers)
    assert _pipeline(c, headers, repo_id)["current_stage"] == "approved"

    c.post(f"/api/repositories/{repo_id}/candidate-patches/{patch['id']}/pull-requests", json={"dry_run": True}, headers=headers)
    data = _pipeline(c, headers, repo_id)
    assert data["current_stage"] == "pull_request"
    assert data["stages"]["pull_request"]["latest"]["status"] == "PLANNED"
    assert data["stages"]["candidate_patch"]["latest"]["patch_sha256"] == patch["patch_sha256"]


def test_pipeline_not_found_and_owner_scope(tmp_path):
    c = TestClient(app)
    headers, user = _auth(c)
    repo_id = _setup(c, headers, user, tmp_path)
    r = c.get(f"/api/repositories/{repo_id}/findings/nope/pipeline", headers=headers)
    assert r.status_code == 404
    other_headers, _ = _auth(c, "pipe-other@example.com")
    r = c.get(f"/api/repositories/{repo_id}/findings/pipe-finding/pipeline", headers=other_headers)
    assert r.status_code == 404
