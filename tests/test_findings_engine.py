from datetime import datetime, timezone

from findings.engine import build_findings


def _inventory(**overrides):
    base = {
        "schema_version": "1.1",
        "repository": "demo",
        "scanned_at": "2026-01-01T00:00:00+00:00",
        "scan_mode": "read-only-manifest-inventory",
        "files_inspected": 10,
        "truncated": False,
        "languages": ["Python"],
        "manifests": ["requirements.txt"],
        "lockfiles": ["uv.lock"],
        "workspaces": [],
        "unsupported_manifests": [],
        "incomplete": [],
        "resolved_dependency_count": 0,
        "resolved_dependencies": [],
        "dependency_count": 0,
        "dependencies": [],
        "test_configuration": [],
        "ci_workflows": [],
        "limitations": [],
    }
    base.update(overrides)
    return base


def test_findings_are_deterministic_and_stable_ids():
    inv = _inventory(
        manifests=["package.json"],
        lockfiles=[],
        dependencies=[{"ecosystem": "npm", "name": "react", "declared_version": "^18.0.0", "source": "package.json [dependencies]"}],
    )
    updates = {"results": [{"ecosystem": "npm", "name": "react", "resolved_version": "18.0.0", "latest_stable_version": "19.0.0", "status": "UPDATE_AVAILABLE", "registry": "registry.npmjs.org"}]}
    now = datetime(2026, 1, 1, tzinfo=timezone.utc)
    a = build_findings(inv, dependency_updates=updates, now=now)
    b = build_findings(inv, dependency_updates=updates, now=now)
    assert a == b
    assert a["findings"][0]["finding_id"].startswith("fp-")
    # same input different time should keep same finding_id
    c = build_findings(inv, dependency_updates=updates, now=datetime(2026, 2, 1, tzinfo=timezone.utc))
    assert c["findings"][0]["finding_id"] == a["findings"][0]["finding_id"]


def test_outdated_dependency_finding_has_evidence_and_target():
    inv = _inventory()
    updates = {"results": [{"ecosystem": "python", "name": "requests", "resolved_version": "2.31.0", "latest_stable_version": "2.32.3", "status": "UPDATE_AVAILABLE", "registry": "pypi.org"}]}
    report = build_findings(inv, dependency_updates=updates, now=datetime(2026, 1, 1, tzinfo=timezone.utc))
    finding = next(f for f in report["findings"] if f["category"] == "OUTDATED_DEPENDENCY")
    assert finding["affected_component"] == "requests"
    assert finding["installed_version"] == "2.31.0"
    assert finding["target_version"] == "2.32.3"
    assert finding["status"] == "OPEN"
    assert finding["verification_status"] == "NOT_RUN"
    assert finding["evidence"]
    assert finding["recommended_action"]


def test_invalid_constraint_finding():
    inv = _inventory(resolved_dependencies=[{
        "ecosystem": "python", "name": "httpx", "resolved_version": "0.20.0", "lockfile": "uv.lock",
        "scope": "DIRECT", "constraint_assessment": "OUTSIDE_DECLARED_RANGE",
        "manifest_evidence": [{"source": "requirements.txt", "declared_version": ">=0.27"}],
    }])
    report = build_findings(inv, now=datetime(2026, 1, 1, tzinfo=timezone.utc))
    finding = next(f for f in report["findings"] if f["category"] == "INVALID_CONSTRAINT")
    assert finding["severity"] == "MEDIUM"
    assert finding["confidence"] == "HIGH"
    assert any(e["source"] == "requirements.txt" for e in finding["evidence"])


def test_unparseable_declared_constraint_finding():
    inv = _inventory(dependencies=[
        {"ecosystem": "python", "name": "flask", "declared_version": ">=unknown-version", "source": "requirements.txt"},
        {"ecosystem": "python", "name": "requests", "declared_version": "==2.31.0", "source": "requirements.txt"},
        {"ecosystem": "python", "name": "vcsdep", "declared_version": "@ git+https://example.com/x", "source": "requirements.txt"},
        {"ecosystem": "node", "name": "left-pad", "declared_version": "not-a-range", "source": "package.json"},
    ])
    report = build_findings(inv, now=datetime(2026, 1, 1, tzinfo=timezone.utc))
    invalid = [f for f in report["findings"] if f["category"] == "INVALID_CONSTRAINT"]
    assert len(invalid) == 1
    finding = invalid[0]
    assert finding["affected_component"] == "flask"
    assert finding["severity"] == "MEDIUM"
    assert finding["confidence"] == "HIGH"
    assert any("unknown-version" in (e.get("detail") or "") for e in finding["evidence"])
    assert finding["source_files"] == ["requirements.txt"]
    # Stable identity across runs with identical input.
    again = build_findings(inv, now=datetime(2026, 1, 1, tzinfo=timezone.utc))
    assert [f["finding_id"] for f in again["findings"] if f["category"] == "INVALID_CONSTRAINT"] == [finding["finding_id"]]


def test_missing_lockfiles_reported_with_evidence():
    inv = _inventory(manifests=["package.json"], lockfiles=[], languages=["JavaScript"])
    report = build_findings(inv, now=datetime(2026, 1, 1, tzinfo=timezone.utc))
    categories = {f["category"] for f in report["findings"]}
    assert "MISSING_LOCKFILE" in categories
    f = next(x for x in report["findings"] if x["category"] == "MISSING_LOCKFILE" and x["ecosystem"] == "npm")
    assert f["confidence"] in {"HIGH", "MEDIUM"}


def test_malformed_lockfile_from_incomplete():
    inv = _inventory(incomplete=[{"source": "package-lock.json", "reason": "JSON parse error: JSONDecodeError"}])
    report = build_findings(inv, now=datetime(2026, 1, 1, tzinfo=timezone.utc))
    f = next(x for x in report["findings"] if x["category"] == "MALFORMED_LOCKFILE")
    assert f["affected_component"] == "package-lock.json"
    assert f["evidence"][0]["source"] == "package-lock.json"


def test_unsupported_manifest_reported():
    inv = _inventory(unsupported_manifests=[{"source": "pom.xml", "reason": "pom.xml detected but not parsed by this scanner version"}])
    report = build_findings(inv, now=datetime(2026, 1, 1, tzinfo=timezone.utc))
    f = next(x for x in report["findings"] if x["category"] == "UNSUPPORTED_MANIFEST")
    assert f["severity"] == "INFO"
    assert f["confidence"] == "HIGH"


def test_incomplete_inventory_truncation_reported():
    inv = _inventory(truncated=True, files_inspected=10000)
    report = build_findings(inv, now=datetime(2026, 1, 1, tzinfo=timezone.utc))
    assert any(f["category"] == "INCOMPLETE_INVENTORY" for f in report["findings"])


def test_security_advisory_not_created_without_match():
    report = build_findings(_inventory(), advisories=[
        {"advisory_id": "GHSA-1", "package": "pkg", "ecosystem": "python", "installed_version": "1.0.0", "status": "AFFECTED_UNKNOWN"}
    ], now=datetime(2026, 1, 1, tzinfo=timezone.utc))
    assert not any(f["category"] == "SECURITY_ADVISORY" for f in report["findings"])


def test_security_advisory_creates_finding_with_source():
    report = build_findings(_inventory(), advisories=[
        {"advisory_id": "GHSA-2", "package": "requests", "ecosystem": "python", "installed_version": "2.31.0", "fixed_version": "2.32.0", "severity": "HIGH", "summary": "Issue", "source": "OSV", "url": "https://osv.dev/vulnerability/GHSA-2", "status": "VULNERABLE"}
    ], now=datetime(2026, 1, 1, tzinfo=timezone.utc))
    f = next(x for x in report["findings"] if x["category"] == "SECURITY_ADVISORY")
    assert f["advisory_ids"] == ["GHSA-2"]
    assert f["target_version"] == "2.32.0"
    assert any(e["type"] == "advisory" and e["data"].get("advisory_id") == "GHSA-2" for e in f["evidence"])


def test_no_false_transitive_claims_in_scope_evidence():
    # engine should not invent scope; it consumes inventory
    inv = _inventory(resolved_dependencies=[{
        "ecosystem": "python", "name": "urllib3", "resolved_version": "2.2.0", "lockfile": "uv.lock",
        "scope": "UNKNOWN", "constraint_assessment": "UNKNOWN", "manifest_evidence": []
    }])
    report = build_findings(inv, now=datetime(2026, 1, 1, tzinfo=timezone.utc))
    assert not any("transitive" in str(f.get("description", "")).lower() and f.get("category") == "INVALID_CONSTRAINT" for f in report["findings"])


def test_summary_counts():
    inv = _inventory(truncated=True)
    report = build_findings(inv, now=datetime(2026, 1, 1, tzinfo=timezone.utc))
    assert report["finding_count"] == len(report["findings"])
    assert report["summary"]["by_status"]["OPEN"] == report["finding_count"]
    assert sum(report["summary"]["by_severity"].values()) == report["finding_count"]