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
    assert report["dependency_count"] == 5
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
