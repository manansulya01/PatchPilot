from datetime import datetime, timezone

from fastapi.testclient import TestClient

from app import app


def _auth(client, email="pr@example.com", password="password123"):
    r = client.post("/api/auth/register", json={"email": email, "password": password})
    if r.status_code == 400 and "already registered" in r.text.lower():
        r = client.post("/api/auth/login", json={"email": email, "password": password})
    data = r.json()
    return {"Authorization": f"Bearer {data['token']}"}, data["user"]


class FakeGitHubClient:
    instances = []
    fail_pull_with_rate_limit = False

    def __init__(self, token=None, repo_full_name=None):
        self.token = token
        self.repo_full_name = repo_full_name
        self.calls = []
        FakeGitHubClient.instances.append(self)

    def get_repository(self):
        self.calls.append(("get_repository",))
        return {"default_branch": "main", "full_name": self.repo_full_name}

    def get_branch_sha(self, branch):
        self.calls.append(("get_branch_sha", branch))
        return "basecommitsha123"

    def get_commit_tree_sha(self, sha):
        self.calls.append(("get_commit_tree_sha", sha))
        return "basetreesha123"

    def create_blob(self, content):
        self.calls.append(("create_blob", content))
        return "blobsha-" + str(len(self.calls))

    def create_tree(self, base_tree, entries):
        self.calls.append(("create_tree", base_tree, entries))
        return "newtreesha123"

    def create_commit(self, message, tree, parents):
        self.calls.append(("create_commit", message, tree, parents))
        return "newcommitsha123"

    def create_ref(self, ref, sha):
        self.calls.append(("create_ref", ref, sha))
        return {"ref": ref, "object": {"sha": sha}}

    def create_pull(self, title, body, head, base):
        self.calls.append(("create_pull", title, body, head, base))
        if FakeGitHubClient.fail_pull_with_rate_limit:
            from core.github_api import GitHubRateLimitError
            raise GitHubRateLimitError(403, "GitHub rate limit exceeded. Retry after 60 seconds.", retry_after_seconds=60)
        return {"number": 777, "html_url": "https://github.com/octocat/hello/pull/777", "state": "open"}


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
            id="fnd-pr", repository_id=repo_id, finding_key="pr-finding",
            category="OUTDATED_DEPENDENCY", title="Outdated dependency: requests",
            description="fixture", affected_component="requests", ecosystem="pypi",
            installed_version="2.31.0", target_version="2.32.3", severity="HIGH", confidence="HIGH",
            evidence_json=[], source_files_json=["requirements.txt"], explanation="",
            recommended_action="Update requests.", verification_status="NOT_RUN", status="OPEN",
            advisory_ids_json=[], tags_json=[], latest_scan_id=None, raw_json={},
            first_detected_at=now, last_detected_at=now,
        ))
    plan = c.post(f"/api/repositories/{repo_id}/findings/pr-finding/repair-plans", json={}, headers=headers).json()
    patch = c.post(f"/api/repositories/{repo_id}/repair-plans/{plan['id']}/candidate-patches", headers=headers).json()

    from core.github_store import create_or_update_connection, link_local_repository, upsert_repo_link

    conn = create_or_update_connection(user_id=user["id"], provider="pat", github_login="octocat", access_token="ghp_fake", status="active")
    link = upsert_repo_link(conn["id"], user["id"], {"id": 555, "name": "hello", "full_name": "octocat/hello", "default_branch": "main", "clone_url": "https://github.com/octocat/hello.git", "owner": {"login": "octocat"}})
    link_local_repository(link["id"], user["id"], repo_id)
    return repo_id, repo_dir, plan, patch


def _insert_passed_verification(repo_id, patch, plan):
    from core.db import db_session
    from core.models import VerificationRun

    now = datetime.now(timezone.utc)
    with db_session() as session:
        session.add(VerificationRun(
            id="ver-passed-1", repository_id=repo_id, candidate_patch_id=patch["id"],
            repair_plan_id=plan["id"], finding_key=patch["finding_key"], check_name="pytest",
            mode="patched", status="PASSED", runner_kind="local_copy_subprocess",
            isolation_level="temp_copy_process", patch_sha256=patch["patch_sha256"],
            command_json=["pytest", "-q"], exit_code=0, timed_out=False,
            stdout_text="1 passed", stderr_text="", stdout_truncated=False, stderr_truncated=False,
            error_detail="", duration_ms=100, started_at=now, completed_at=now,
            environment_json={}, triggered_by_user_id=None, created_at=now, metadata_json={},
        ))


def _fake(monkeypatch):
    FakeGitHubClient.instances = []
    FakeGitHubClient.fail_pull_with_rate_limit = False
    monkeypatch.setattr("core.pull_requests.GitHubClient", FakeGitHubClient)


def test_approval_requires_passed_verification_then_dry_run_pr(tmp_path, monkeypatch):
    _fake(monkeypatch)
    c = TestClient(app)
    headers, user = _auth(c)
    repo_id, _repo_dir, plan, patch = _setup(c, headers, user, tmp_path)

    r = c.post(f"/api/repositories/{repo_id}/candidate-patches/{patch['id']}/approvals", json={"decision": "APPROVED"}, headers=headers)
    assert r.status_code == 409

    _insert_passed_verification(repo_id, patch, plan)
    r = c.post(f"/api/repositories/{repo_id}/candidate-patches/{patch['id']}/approvals", json={"decision": "APPROVED", "note": "reviewed"}, headers=headers)
    assert r.status_code == 201, r.text
    assert r.json()["verification_run_id"] == "ver-passed-1"

    r = c.post(f"/api/repositories/{repo_id}/candidate-patches/{patch['id']}/pull-requests", json={"dry_run": True}, headers=headers)
    assert r.status_code == 201, r.text
    record = r.json()
    assert record["status"] == "PLANNED"
    assert record["dry_run"] is True
    assert record["head_branch"].startswith("patchpilot/requests-")
    assert patch["patch_sha256"] in record["pr_body"]
    assert FakeGitHubClient.instances == []


def test_live_pull_request_created_via_git_data_api(tmp_path, monkeypatch):
    _fake(monkeypatch)
    c = TestClient(app)
    headers, user = _auth(c)
    repo_id, _repo_dir, plan, patch = _setup(c, headers, user, tmp_path)
    _insert_passed_verification(repo_id, patch, plan)
    c.post(f"/api/repositories/{repo_id}/candidate-patches/{patch['id']}/approvals", json={"decision": "APPROVED"}, headers=headers)

    r = c.post(f"/api/repositories/{repo_id}/candidate-patches/{patch['id']}/pull-requests", json={"dry_run": False}, headers=headers)
    assert r.status_code == 201, r.text
    record = r.json()
    assert record["status"] == "OPEN"
    assert record["pr_number"] == 777
    assert record["base_branch"] == "main"
    assert "ver-passed-1" in record["pr_body"]
    assert "never merges" in record["pr_body"]

    assert len(FakeGitHubClient.instances) == 1
    calls = FakeGitHubClient.instances[0].calls
    names = [call[0] for call in calls]
    assert names == ["get_repository", "get_branch_sha", "get_commit_tree_sha", "create_blob", "create_tree", "create_commit", "create_ref", "create_pull"]
    blob_call = next(call for call in calls if call[0] == "create_blob")
    assert blob_call[1] == "requests==2.32.3\n"
    tree_call = next(call for call in calls if call[0] == "create_tree")
    assert tree_call[2][0]["path"] == "requirements.txt"


def test_pull_request_requires_approval(tmp_path, monkeypatch):
    _fake(monkeypatch)
    c = TestClient(app)
    headers, user = _auth(c)
    repo_id, _repo_dir, plan, patch = _setup(c, headers, user, tmp_path)
    _insert_passed_verification(repo_id, patch, plan)
    r = c.post(f"/api/repositories/{repo_id}/candidate-patches/{patch['id']}/pull-requests", json={"dry_run": True}, headers=headers)
    assert r.status_code == 409


def test_latest_rejection_blocks_pull_request(tmp_path, monkeypatch):
    _fake(monkeypatch)
    c = TestClient(app)
    headers, user = _auth(c)
    repo_id, _repo_dir, plan, patch = _setup(c, headers, user, tmp_path)
    _insert_passed_verification(repo_id, patch, plan)
    c.post(f"/api/repositories/{repo_id}/candidate-patches/{patch['id']}/approvals", json={"decision": "APPROVED"}, headers=headers)
    c.post(f"/api/repositories/{repo_id}/candidate-patches/{patch['id']}/approvals", json={"decision": "REJECTED", "note": "needs work"}, headers=headers)
    r = c.post(f"/api/repositories/{repo_id}/candidate-patches/{patch['id']}/pull-requests", json={"dry_run": True}, headers=headers)
    assert r.status_code == 409


def test_github_failure_records_failed_pull_request(tmp_path, monkeypatch):
    _fake(monkeypatch)
    FakeGitHubClient.fail_pull_with_rate_limit = True
    c = TestClient(app)
    headers, user = _auth(c)
    repo_id, _repo_dir, plan, patch = _setup(c, headers, user, tmp_path)
    _insert_passed_verification(repo_id, patch, plan)
    c.post(f"/api/repositories/{repo_id}/candidate-patches/{patch['id']}/approvals", json={"decision": "APPROVED"}, headers=headers)

    r = c.post(f"/api/repositories/{repo_id}/candidate-patches/{patch['id']}/pull-requests", json={"dry_run": False}, headers=headers)
    assert r.status_code == 429
    records = c.get(f"/api/repositories/{repo_id}/pull-requests?candidate_patch_id={patch['id']}", headers=headers).json()["items"]
    assert len(records) == 1
    assert records[0]["status"] == "FAILED"
    assert "GitHubRateLimitError" in records[0]["error_detail"]
