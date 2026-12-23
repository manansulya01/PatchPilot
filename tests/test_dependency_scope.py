from dependency_scope import annotate_dependency_scope


def test_matches_direct_dependencies_and_evaluates_python_constraints():
    resolved = [
        {"ecosystem": "python", "name": "Fast_API", "resolved_version": "0.115.6", "lockfile": "uv.lock"},
        {"ecosystem": "python", "name": "httpx", "resolved_version": "0.20.0", "lockfile": "uv.lock"},
        {"ecosystem": "npm", "name": "react", "resolved_version": "19.0.0", "lockfile": "package-lock.json"},
    ]
    declared = [
        {"ecosystem": "python", "name": "fast-api[extra]", "declared_version": ">=0.110,<1", "source": "pyproject.toml"},
        {"ecosystem": "python", "name": "httpx", "declared_version": ">=0.27", "source": "requirements.txt"},
        {"ecosystem": "npm", "name": "react", "declared_version": "^19.0.0", "source": "package.json [dependencies]"},
    ]

    results = annotate_dependency_scope(resolved, declared)
    by_name = {item["name"]: item for item in results}

    assert by_name["Fast_API"]["scope"] == "DIRECT"
    assert by_name["Fast_API"]["constraint_assessment"] == "ALLOWED"
    assert by_name["httpx"]["constraint_assessment"] == "OUTSIDE_DECLARED_RANGE"
    assert by_name["react"]["scope"] == "DIRECT"
    assert by_name["react"]["constraint_assessment"] == "UNKNOWN"
    assert by_name["react"]["manifest_evidence"][0]["source"] == "package.json [dependencies]"


def test_absent_manifest_match_is_not_mislabeled_transitive():
    resolved = [{"ecosystem": "python", "name": "urllib3", "resolved_version": "2.2.0"}]

    result = annotate_dependency_scope(resolved, [])[0]

    assert result["scope"] == "UNKNOWN"
    assert "transitivity" in result["constraint_note"].lower() or "unknown" in result["constraint_note"].lower()


def test_truncated_inventory_keeps_unmatched_scope_unknown():
    resolved = [{"ecosystem": "npm", "name": "left-pad", "resolved_version": "1.3.0"}]

    result = annotate_dependency_scope(resolved, [], inventory_truncated=True)[0]

    assert result["scope"] == "UNKNOWN"
    assert result["constraint_assessment"] == "UNKNOWN"
