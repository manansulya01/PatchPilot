import json

import pytest

from repository_scanner import scan_repository


def test_parses_setup_cfg_install_requires_and_extras(tmp_path):
    (tmp_path / "setup.cfg").write_text(
        "[options]\n"
        "install_requires =\n"
        "    requests>=2.31\n"
        "    urllib3<3; python_version>'3.8'\n"
        "\n"
        "[options.extras_require]\n"
        "dev =\n"
        "    pytest>=8\n",
        encoding="utf-8",
    )

    report = scan_repository(tmp_path)

    deps = {(d["name"], d["source"]) for d in report["dependencies"]}
    assert ("requests", "setup.cfg") in deps
    assert ("urllib3", "setup.cfg") in deps
    assert ("pytest", "setup.cfg [extras:dev]") in deps
    assert "setup.cfg" in report["manifests"]


def test_parses_pipfile_and_pipfile_lock(tmp_path):
    (tmp_path / "Pipfile").write_text(
        '[packages]\nrequests = "*"\n\n[dev-packages]\npytest = ">=8.0"\n',
        encoding="utf-8",
    )
    (tmp_path / "Pipfile.lock").write_text(
        json.dumps({
            "_meta": {"hash": {"sha256": "x"}},
            "default": {"requests": {"version": "==2.32.3"}},
            "develop": {"pytest": {"version": "==8.3.2"}},
        }),
        encoding="utf-8",
    )

    report = scan_repository(tmp_path)

    assert "Pipfile" in report["manifests"]
    assert "Pipfile.lock" in report["lockfiles"]
    names = {d["name"] for d in report["dependencies"]}
    assert {"requests", "pytest"} <= names
    resolved = {(d["name"], d["resolved_version"]) for d in report["resolved_dependencies"]}
    assert ("requests", "2.32.3") in resolved
    assert ("pytest", "8.3.2") in resolved


def test_parses_pyproject_pep735_dependency_groups_and_build_system(tmp_path):
    (tmp_path / "pyproject.toml").write_text(
        "[project]\nname='demo'\ndependencies=['fastapi>=0.115']\n\n"
        "[dependency-groups]\ndev=['pytest>=8']\n\n"
        "[build-system]\nrequires=['setuptools>=68', 'wheel']\nbuild-backend='setuptools.build_meta'\n",
        encoding="utf-8",
    )

    report = scan_repository(tmp_path)
    deps = {(d["name"], d["source"]) for d in report["dependencies"]}
    assert ("fastapi", "pyproject.toml") in deps
    assert ("pytest", "pyproject.toml [dependency-group:dev]") in deps
    assert ("setuptools", "pyproject.toml [build-system]") in deps
    assert ("wheel", "pyproject.toml [build-system]") in deps


def test_setup_py_is_reported_as_incomplete_not_falsely_parsed(tmp_path):
    (tmp_path / "setup.py").write_text("from setuptools import setup\nsetup(install_requires=['evil'])\n", encoding="utf-8")

    report = scan_repository(tmp_path)

    assert "setup.py" in report["manifests"]
    assert report["dependency_count"] == 0
    assert any(i["source"] == "setup.py" and "not statically parsed" in i["reason"] for i in report["incomplete"])


def test_detects_workspaces_and_monorepo_signals(tmp_path):
    (tmp_path / "package.json").write_text(json.dumps({
        "name": "root",
        "private": True,
        "workspaces": ["packages/*"],
    }), encoding="utf-8")
    (tmp_path / "pnpm-workspace.yaml").write_text("packages:\n  - 'packages/*'\n", encoding="utf-8")

    report = scan_repository(tmp_path)

    types = {w["type"] for w in report["workspaces"]}
    assert "npm-workspaces" in types
    assert "pnpm-workspace" in types


def test_detects_unsupported_manifest_files(tmp_path):
    (tmp_path / "pom.xml").write_text("<project></project>", encoding="utf-8")
    (tmp_path / "go.mod").write_text("module example.com/demo\n", encoding="utf-8")

    report = scan_repository(tmp_path)

    sources = {u["source"] for u in report["unsupported_manifests"]}
    assert "pom.xml" in sources
    assert "go.mod" in sources


def test_requirement_file_continuations_and_options(tmp_path):
    (tmp_path / "requirements.txt").write_text(
        "# comment\n"
        "requests>=2.31 \\\n"
        "  --hash=sha256:abc\n"
        "-r other.txt\n"
        "--index-url https://example.invalid/simple\n"
        "flask==3.0.0\n",
        encoding="utf-8",
    )

    report = scan_repository(tmp_path)
    names = {d["name"] for d in report["dependencies"]}
    assert "flask" in names
    assert "requests" in names
    # -r reference reported as incomplete, not silently ignored
    assert any("-r" in i["reason"] or "references another file" in i["reason"] for i in report["incomplete"])


def test_npm_lockfile_marks_direct_root_dependencies(tmp_path):
    (tmp_path / "package.json").write_text(json.dumps({
        "dependencies": {"react": "^19.0.0"}
    }), encoding="utf-8")
    (tmp_path / "package-lock.json").write_text(json.dumps({
        "lockfileVersion": 3,
        "packages": {
            "": {"name": "app", "dependencies": {"react": "^19.0.0"}},
            "node_modules/react": {"version": "19.0.0"},
            "node_modules/scheduler": {"version": "0.25.0"},
        },
    }), encoding="utf-8")

    report = scan_repository(tmp_path)
    by_name = {d["name"]: d for d in report["resolved_dependencies"]}
    assert by_name["react"]["scope"] == "DIRECT"
    # scheduler has no manifest match and no transitive evidence in v3 flat lockfile - must be UNKNOWN
    assert by_name["scheduler"]["scope"] == "UNKNOWN"
    assert by_name["scheduler"]["constraint_assessment"] == "UNKNOWN"


def test_npm_v1_nested_dependencies_can_be_classified_transitive_with_evidence(tmp_path):
    (tmp_path / "package-lock.json").write_text(json.dumps({
        "name": "legacy-app",
        "lockfileVersion": 1,
        "dependencies": {
            "parent": {
                "version": "2.0.0",
                "dependencies": {"nested": {"version": "3.1.4"}},
            },
        },
    }), encoding="utf-8")

    report = scan_repository(tmp_path)
    by_name = {d["name"]: d for d in report["resolved_dependencies"]}
    assert by_name["parent"]["scope"] in {"DIRECT", "UNKNOWN"}  # depth 0 but no manifest match
    # nested has lockfile transitive evidence
    assert by_name["nested"]["scope"] == "TRANSITIVE"
    assert any(e.get("type") == "lockfile" for e in by_name["nested"].get("scope_evidence", []))


def test_yarn_lock_is_parsed_conservatively(tmp_path):
    (tmp_path / "yarn.lock").write_text(
        '# yarn lockfile v1\n\n'
        'lodash@^4.17.0:\n'
        '  version "4.17.21"\n'
        '  resolved "https://registry.yarnpkg.com/lodash/-/lodash-4.17.21.tgz"\n',
        encoding="utf-8",
    )

    report = scan_repository(tmp_path)
    assert "yarn.lock" in report["lockfiles"]
    resolved = {(d["name"], d["resolved_version"]) for d in report["resolved_dependencies"]}
    assert ("lodash", "4.17.21") in resolved
    # Conservative: should report incomplete/limitation, not claim directness
    assert any("yarn.lock" in i.get("source", "") for i in report["incomplete"])


def test_pnpm_lock_is_parsed_when_pyyaml_available(tmp_path):
    pytest.importorskip("yaml")
    (tmp_path / "pnpm-lock.yaml").write_text(
        "lockfileVersion: '9.0'\n"
        "packages:\n"
        "  react@19.0.0:\n"
        "    resolution: {integrity: sha512-test}\n",
        encoding="utf-8",
    )

    report = scan_repository(tmp_path)
    assert "pnpm-lock.yaml" in report["lockfiles"]
    resolved = {(d["name"], d["resolved_version"]) for d in report["resolved_dependencies"]}
    assert ("react", "19.0.0") in resolved


def test_large_repo_is_bounded_by_limits(tmp_path):
    for i in range(20):
        (tmp_path / f"f{i}.py").write_text("x=1\n", encoding="utf-8")
    # Create many deps
    req_lines = "\n".join([f"pkg{i}==1.0.{i}" for i in range(50)])
    (tmp_path / "requirements.txt").write_text(req_lines, encoding="utf-8")

    report = scan_repository(tmp_path, max_files=10)
    assert report["truncated"] is True
    assert report["files_inspected"] == 10


def test_every_dependency_has_traceable_source(tmp_path):
    (tmp_path / "requirements.txt").write_text("requests==2.32.3\n", encoding="utf-8")
    (tmp_path / "package.json").write_text(json.dumps({"dependencies": {"react": "19.0.0"}}), encoding="utf-8")
    (tmp_path / "uv.lock").write_text('[[package]]\nname="requests"\nversion="2.32.3"\n', encoding="utf-8")

    report = scan_repository(tmp_path)
    for dep in report["dependencies"]:
        assert dep.get("source")
        assert dep.get("name")
        assert dep.get("ecosystem") in {"python", "npm"}
    for dep in report["resolved_dependencies"]:
        assert dep.get("lockfile")
        assert dep.get("scope") in {"DIRECT", "TRANSITIVE", "UNKNOWN"}
        assert "constraint_assessment" in dep


def test_malformed_manifests_reported_as_incomplete(tmp_path):
    (tmp_path / "pyproject.toml").write_text("[project\nname='broken'", encoding="utf-8")
    (tmp_path / "package.json").write_text("{broken", encoding="utf-8")
    (tmp_path / "setup.cfg").write_text("[options\ninstall_requires = requests", encoding="utf-8")

    report = scan_repository(tmp_path)
    assert "pyproject.toml" in report["manifests"]
    assert "package.json" in report["manifests"]
    assert "setup.cfg" in report["manifests"]
    assert len(report["incomplete"]) >= 3
    assert report["dependency_count"] == 0


def test_no_false_transitive_for_unmatched_manifest_packages(tmp_path):
    (tmp_path / "uv.lock").write_text(
        '[[package]]\nname="urllib3"\nversion="2.2.0"\n',
        encoding="utf-8",
    )

    report = scan_repository(tmp_path)
    assert report["resolved_dependencies"][0]["scope"] == "UNKNOWN"
    assert report["resolved_dependencies"][0]["scope"] != "TRANSITIVE"


def test_broadened_requirements_file_patterns(tmp_path):
    (tmp_path / "dev-requirements.txt").write_text("pytest==8.3.2\n", encoding="utf-8")
    (tmp_path / "requirements-dev.in").write_text("black>=24\n", encoding="utf-8")

    report = scan_repository(tmp_path)

    names = {d["name"] for d in report["dependencies"]}
    assert "pytest" in names
    assert "black" in names


def test_poetry_group_dependencies_parsed(tmp_path):
    (tmp_path / "pyproject.toml").write_text(
        "[tool.poetry]\nname='demo'\nversion='0.1.0'\n\n"
        "[tool.poetry.dependencies]\npython='^3.11'\nrequests='^2.31'\n\n"
        "[tool.poetry.group.dev.dependencies]\npytest='^8.0'\n",
        encoding="utf-8",
    )

    report = scan_repository(tmp_path)
    deps = {(d["name"], d["source"]) for d in report["dependencies"]}
    assert ("requests", "pyproject.toml [poetry.dependencies]") in deps
    assert ("pytest", "pyproject.toml [poetry.group.dev]") in deps
