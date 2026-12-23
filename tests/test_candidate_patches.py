import hashlib
from datetime import datetime, timezone

from fastapi.testclient import TestClient

from app import app


def _auth(client, email="patch@example.com", password="password123"):
    r = client.post("/api/auth/register", json={"email": email, "password": password})
    if r.status_code == 400 and "already registered" in r.text.lower():
        r = client.post("/api/auth/login", json={"email": email, "password": password})
    data = r.json()
    return {"Authorization": f"Bearer {data['token']}"}, data["user"]


def _setup_repo(c, headers, tmp_path, files):
    repo_dir = tmp_path / "repo"
    repo_dir.mkdir()
    for name, content in files.items():
        (repo_dir / name).write_text(content, encoding="utf-8")
    r = c.post("/api/repositories", json={"name": "r", "path": str(repo_dir)}, headers=headers)
    return r.json()["id"], repo_dir


def _insert_finding(repo_id, key, source_files, **overrides):
    from core.db import db_session
    from core.models import Finding

    values = dict(
        category="OUTDATED_DEPENDENCY",
        title="Outdated dependency: requests",
        description="requests is outdated.",
        affected_component="requests",
        ecosystem="pypi",
        installed_version="2.31.0",
        target_version="2.32.3",
        severity="HIGH",
        confidence="HIGH",
        evidence_json=[],
        source_files_json=source_files,
        explanation="",
        recommended_action="Update requests.",
        verification_status="NOT_RUN",
        status="OPEN",
        advisory_ids_json=[],
        tags_json=[],
        latest_scan_id=None,
        raw_json={},
    )
    values.update(overrides)
    now = datetime.now(timezone.utc)
    with db_session() as session:
        session.add(Finding(id=f"fnd_{key}", repository_id=repo_id, finding_key=key, first_detected_at=now, last_detected_at=now, **values))
    return key


def _make_plan(c, headers, repo_id, key):
    r = c.post(f"/api/repositories/{repo_id}/findings/{key}/repair-plans", json={}, headers=headers)
    assert r.status_code == 201, r.text
    return r.json()


def test_candidate_patch_generated_for_requirements(tmp_path):
    c = TestClient(app)
    headers, _ = _auth(c)
    repo_id, repo_dir = _setup_repo(c, headers, tmp_path, {"requirements.txt": "requests==2.31.0\nflask==3.0.0\n"})
    key = _insert_finding(repo_id, "cp-req", ["requirements.txt"])
    plan = _make_plan(c, headers, repo_id, key)
    assert plan["actionable"] is True

    r = c.post(f"/api/repositories/{repo_id}/repair-plans/{plan['id']}/candidate-patches", headers=headers)
    assert r.status_code == 201, r.text
    patch = r.json()
    assert patch["status"] == "GENERATED"
    assert patch["changed_files"] == ["requirements.txt"]
    assert "-requests==2.31.0" in patch["patch_text"]
    assert "+requests==2.32.3" in patch["patch_text"]
    assert patch["patch_sha256"] == hashlib.sha256(patch["patch_text"].encode("utf-8")).hexdigest()
    assert patch["validation"]["apply_check"]["status"] == "PASSED"
    assert patch["verification_status"] == "NOT_RUN"
    # Source tree untouched by generation
    assert (repo_dir / "requirements.txt").read_text(encoding="utf-8") == "requests==2.31.0\nflask==3.0.0\n"

    r = c.get(f"/api/repositories/{repo_id}/candidate-patches?repair_plan_id={plan['id']}", headers=headers)
    assert r.status_code == 200
    assert r.json()["total"] == 1
    assert "patch_text" not in r.json()["items"][0]


def test_candidate_patch_rollback_discards_without_touching_source(tmp_path):
    c = TestClient(app)
    headers, _ = _auth(c)
    repo_id, repo_dir = _setup_repo(c, headers, tmp_path, {"requirements.txt": "requests==2.31.0\n"})
    key = _insert_finding(repo_id, "cp-rollback", ["requirements.txt"])
    plan = _make_plan(c, headers, repo_id, key)
    patch = c.post(f"/api/repositories/{repo_id}/repair-plans/{plan['id']}/candidate-patches", headers=headers).json()

    r = c.post(f"/api/repositories/{repo_id}/candidate-patches/{patch['id']}/rollback", json={"reason": "superseded"}, headers=headers)
    assert r.status_code == 200, r.text
    data = r.json()
    assert data["status"] == "DISCARDED"
    assert data["rollback"]["source_modified"] is False
    assert (repo_dir / "requirements.txt").read_text(encoding="utf-8") == "requests==2.31.0\n"


def test_candidate_patch_rejected_for_non_actionable_plan(tmp_path):
    c = TestClient(app)
    headers, _ = _auth(c)
    repo_id, _ = _setup_repo(c, headers, tmp_path, {"requirements.txt": "requests==2.31.0\n"})
    key = _insert_finding(repo_id, "cp-blocked", ["requirements.txt"], target_version=None)
    plan = _make_plan(c, headers, repo_id, key)
    assert plan["actionable"] is False
    r = c.post(f"/api/repositories/{repo_id}/repair-plans/{plan['id']}/candidate-patches", headers=headers)
    assert r.status_code == 409


def test_candidate_patch_no_matching_pin_returns_422(tmp_path):
    c = TestClient(app)
    headers, _ = _auth(c)
    repo_id, _ = _setup_repo(c, headers, tmp_path, {"requirements.txt": "requests==9.9.9\n"})
    key = _insert_finding(repo_id, "cp-nomatch", ["requirements.txt"])
    plan = _make_plan(c, headers, repo_id, key)
    r = c.post(f"/api/repositories/{repo_id}/repair-plans/{plan['id']}/candidate-patches", headers=headers)
    assert r.status_code == 422


def test_candidate_patch_package_json_preserves_prefix(tmp_path):
    c = TestClient(app)
    headers, _ = _auth(c)
    repo_id, _ = _setup_repo(c, headers, tmp_path, {"package.json": '{\n  "dependencies": {\n    "lodash": "^4.17.20"\n  }\n}\n'})
    key = _insert_finding(
        repo_id, "cp-pkgjson", ["package.json"],
        title="Outdated dependency: lodash", affected_component="lodash",
        ecosystem="npm", installed_version="4.17.20", target_version="4.17.21",
    )
    plan = _make_plan(c, headers, repo_id, key)
    r = c.post(f"/api/repositories/{repo_id}/repair-plans/{plan['id']}/candidate-patches", headers=headers)
    assert r.status_code == 201, r.text
    assert '"+lodash": "^4.17.21"' in r.json()["patch_text"] or '"lodash": "^4.17.21"' in r.json()["patch_text"]


def test_candidate_patch_owner_scope(tmp_path):
    c = TestClient(app)
    headers, _ = _auth(c, "patch-owner@example.com")
    repo_id, _ = _setup_repo(c, headers, tmp_path, {"requirements.txt": "requests==2.31.0\n"})
    key = _insert_finding(repo_id, "cp-owner", ["requirements.txt"])
    plan = _make_plan(c, headers, repo_id, key)
    patch = c.post(f"/api/repositories/{repo_id}/repair-plans/{plan['id']}/candidate-patches", headers=headers).json()

    other_headers, _ = _auth(c, "patch-other@example.com")
    r = c.get(f"/api/repositories/{repo_id}/candidate-patches/{patch['id']}", headers=other_headers)
    assert r.status_code == 404
    r = c.post(f"/api/repositories/{repo_id}/candidate-patches/nope/rollback", json={}, headers=headers)
    assert r.status_code == 404
