import json

import pytest

from repository_scanner import scan_repository


def test_scans_python_and_node_manifests_without_running_code(tmp_path):
    (tmp_path / "requirements.txt").write_text("fastapi>=0.115\npytest==8.3.2\n# comment\n-r other.txt\n", encoding="utf-8")
    (tmp_path / "pyproject.toml").write_text(
        '[project]\ndependencies = ["httpx>=0.27", "pydantic>=2"]\n'
        '[tool.pytest.ini_options]\naddopts = "-q"\n',
        encoding="utf-8",
    )
    (tmp_path / "package.json").write_text(json.dumps({
        "dependencies": {"react": "^19.0.0"},
        "devDependencies": {"vitest": "^3.0.0"},
        "scripts": {"test": "vitest run"},
    }), encoding="utf-8")
    (tmp_path / "app.py").write_text("raise RuntimeError('must not execute')", encoding="utf-8")
    (tmp_path / "src.ts").write_text("export const value = 1", encoding="utf-8")
    workflow = tmp_path / ".github" / "workflows"
    workflow.mkdir(parents=True)
    (workflow / "tests.yml").write_text("name: tests\n", encoding="utf-8")

    report = scan_repository(tmp_path)

    assert report["scan_mode"] == "read-only-manifest-inventory"
    assert set(report["languages"]) == {"Python", "TypeScript"}
    assert report["dependency_count"] == 6
    assert "requirements.txt" in report["manifests"]
    assert "pyproject.toml" in report["manifests"]
    assert "package.json" in report["manifests"]
    assert "pyproject.toml [pytest]" in report["test_configuration"]
    assert "npm test (script: vitest run)" in report["test_configuration"]
    assert ".github/workflows/tests.yml" in report["ci_workflows"]


def test_ignores_generated_and_dependency_directories(tmp_path):
    ignored = tmp_path / "node_modules"
    ignored.mkdir()
    (ignored / "package.json").write_text('{"dependencies":{"bad":"1"}}', encoding="utf-8")
    (tmp_path / "package.json").write_text('{"dependencies":{"good":"1"}}', encoding="utf-8")

    report = scan_repository(tmp_path)

    assert report["dependency_count"] == 1
    assert report["manifests"] == ["package.json"]


def test_scan_limits_are_reported(tmp_path):
    for index in range(4):
        (tmp_path / f"file{index}.py").write_text("pass\n", encoding="utf-8")

    report = scan_repository(tmp_path, max_files=2)

    assert report["files_inspected"] == 2
    assert report["truncated"] is True


def test_rejects_non_directory_path(tmp_path):
    file_path = tmp_path / "file.txt"
    file_path.write_text("hello", encoding="utf-8")

    with pytest.raises(ValueError, match="existing directory"):
        scan_repository(file_path)


def test_rejects_invalid_limits(tmp_path):
    with pytest.raises(ValueError, match="positive"):
        scan_repository(tmp_path, max_files=0)



def test_reads_resolved_versions_from_supported_lockfiles(tmp_path):
    (tmp_path / "package-lock.json").write_text(json.dumps({
        "lockfileVersion": 3,
        "packages": {
            "": {"name": "sample"},
            "node_modules/lodash": {"version": "4.17.21"},
            "node_modules/@types/node": {"version": "22.10.2"},
            "node_modules/tool/node_modules/debug": {"version": "4.4.0"},
        },
    }), encoding="utf-8")
    (tmp_path / "uv.lock").write_text(
        'version = 1\n'
        '[[package]]\nname = "fastapi"\nversion = "0.115.6"\n'
        '[[package]]\nname = "pydantic"\nversion = "2.10.3"\n',
        encoding="utf-8",
    )
    (tmp_path / "poetry.lock").write_text(
        '[[package]]\nname = "httpx"\nversion = "0.28.1"\n',
        encoding="utf-8",
    )

    report = scan_repository(tmp_path)

    assert set(report["lockfiles"]) == {"package-lock.json", "uv.lock", "poetry.lock"}
    assert report["resolved_dependency_count"] == 6
    resolved = {
        (item["ecosystem"], item["name"], item["resolved_version"])
        for item in report["resolved_dependencies"]
    }
    assert ("npm", "lodash", "4.17.21") in resolved
    assert ("npm", "@types/node", "22.10.2") in resolved
    assert ("npm", "debug", "4.4.0") in resolved
    assert ("python", "fastapi", "0.115.6") in resolved
    assert ("python", "httpx", "0.28.1") in resolved


def test_malformed_lockfiles_are_reported_but_not_interpreted(tmp_path):
    (tmp_path / "package-lock.json").write_text("{not valid json", encoding="utf-8")
    (tmp_path / "uv.lock").write_text("[[package]\nname = ", encoding="utf-8")

    report = scan_repository(tmp_path)

    assert report["lockfiles"] == ["package-lock.json", "uv.lock"]
    assert report["resolved_dependency_count"] == 0
    assert report["resolved_dependencies"] == []



def test_reads_legacy_npm_lockfile_dependency_tree(tmp_path):
    (tmp_path / "package-lock.json").write_text(json.dumps({
        "name": "legacy-app",
        "lockfileVersion": 1,
        "dependencies": {
            "left-pad": {"version": "1.3.0"},
            "parent": {
                "version": "2.0.0",
                "dependencies": {"nested": {"version": "3.1.4"}},
            },
        },
    }), encoding="utf-8")

    report = scan_repository(tmp_path)

    assert report["resolved_dependency_count"] == 3
    assert {(item["name"], item["resolved_version"]) for item in report["resolved_dependencies"]} == {
        ("left-pad", "1.3.0"),
        ("parent", "2.0.0"),
        ("nested", "3.1.4"),
    }
