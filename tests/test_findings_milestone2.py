import json
from datetime import datetime, timezone

from findings.engine import build_findings
from repository_scanner import scan_repository


def test_malformed_and_incomplete_repo_generates_evidence_backed_findings(tmp_path):
    (tmp_path / "package.json").write_text("{bad json", encoding="utf-8")
    (tmp_path / "pyproject.toml").write_text("[project\nname='x'", encoding="utf-8")
    (tmp_path / "package-lock.json").write_text("{bad", encoding="utf-8")

    inv = scan_repository(tmp_path)
    report = build_findings(inv, now=datetime(2026, 1, 1, tzinfo=timezone.utc))

    assert report["finding_count"] >= 2
    for f in report["findings"]:
        assert f["finding_id"]
        assert f["evidence"], f["finding_id"]
        assert f["status"] == "OPEN"
        assert f["verification_status"] == "NOT_RUN"
        assert f["first_detected_at"]
        assert f["last_detected_at"]


def test_no_false_vulnerability_without_advisory_match(tmp_path):
    (tmp_path / "requirements.txt").write_text("requests==2.31.0\n", encoding="utf-8")
    (tmp_path / "uv.lock").write_text('[[package]]\nname="requests"\nversion="2.31.0"\n', encoding="utf-8")
    inv = scan_repository(tmp_path)

    # No advisories provided, and updates say outdated - should be OUTDATED_DEPENDENCY, not SECURITY_ADVISORY
    report = build_findings(inv, dependency_updates={
        "results": [{"ecosystem": "python", "name": "requests", "resolved_version": "2.31.0", "latest_stable_version": "2.32.0", "status": "UPDATE_AVAILABLE", "registry": "pypi.org"}]
    }, now=datetime(2026, 1, 1, tzinfo=timezone.utc))

    categories = {f["category"] for f in report["findings"]}
    assert "OUTDATED_DEPENDENCY" in categories
    assert "SECURITY_ADVISORY" not in categories


def test_unknown_states_explicit_in_inventory_are_preserved(tmp_path):
    (tmp_path / "uv.lock").write_text('[[package]]\nname="urllib3"\nversion="2.2.0"\n', encoding="utf-8")
    inv = scan_repository(tmp_path)
    # resolved dependency should be UNKNOWN scope, not transitive
    dep = inv["resolved_dependencies"][0]
    assert dep["scope"] == "UNKNOWN"

    report = build_findings(inv, now=datetime(2026, 1, 1, tzinfo=timezone.utc))
    # no constraint finding should be invented
    assert not any(f["category"] == "INVALID_CONSTRAINT" for f in report["findings"])


def test_stable_id_across_repeated_scans(tmp_path):
    (tmp_path / "package.json").write_text(json.dumps({"dependencies": {"left-pad": "1.3.0"}}), encoding="utf-8")
    inv1 = scan_repository(tmp_path)
    inv2 = scan_repository(tmp_path)
    r1 = build_findings(inv1, now=datetime(2026, 1, 1, tzinfo=timezone.utc))
    r2 = build_findings(inv2, now=datetime(2026, 2, 1, tzinfo=timezone.utc))
    ids1 = sorted(f["finding_id"] for f in r1["findings"])
    ids2 = sorted(f["finding_id"] for f in r2["findings"])
    assert ids1 == ids2


def test_every_finding_has_traceable_evidence(tmp_path):
    (tmp_path / "package.json").write_text(json.dumps({"name": "demo", "dependencies": {"react": "^18.0.0"}}), encoding="utf-8")
    (tmp_path / "requirements.txt").write_text("flask==2.0.0\n", encoding="utf-8")
    (tmp_path / "uv.lock").write_text('[[package]]\nname="flask"\nversion="1.0.0"\n', encoding="utf-8")  # outside range
    inv = scan_repository(tmp_path)
    report = build_findings(inv, dependency_updates={
        "results": [{"ecosystem": "npm", "name": "react", "resolved_version": "18.2.0", "latest_stable_version": "19.0.0", "status": "UPDATE_AVAILABLE", "registry": "registry.npmjs.org"}]
    }, now=datetime(2026, 1, 1, tzinfo=timezone.utc))
    assert report["findings"]
    for f in report["findings"]:
        assert isinstance(f["evidence"], list) and len(f["evidence"]) >= 1
        for e in f["evidence"]:
            assert e["type"]
            # source may be empty only in rare cases, but detail should be present
            assert e["detail"] or e["source"]