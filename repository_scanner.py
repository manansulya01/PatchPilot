from __future__ import annotations

import json
import os
import re
import tomllib
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from dependency_scope import annotate_dependency_scope

IGNORED_DIRS = {
    ".git", ".hg", ".svn", ".venv", "venv", "env", "__pycache__",
    "node_modules", "dist", "build", ".next", ".tox", ".mypy_cache",
    ".pytest_cache", ".ruff_cache", "coverage", ".idea", ".vscode",
}
SOURCE_EXTENSIONS = {
    ".py": "Python",
    ".js": "JavaScript",
    ".jsx": "JavaScript",
    ".mjs": "JavaScript",
    ".cjs": "JavaScript",
    ".ts": "TypeScript",
    ".tsx": "TypeScript",
}
REQUIREMENT_NAME = re.compile(r"^\s*([A-Za-z0-9][A-Za-z0-9._-]*(?:\[[A-Za-z0-9_,.-]+\])?)\s*(.*)$")
PEP508_NAME = re.compile(r"^\s*([A-Za-z0-9][A-Za-z0-9._-]*)")


def _read_text(path: Path, max_bytes: int) -> str | None:
    try:
        if path.stat().st_size > max_bytes:
            return None
        return path.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError):
        return None


def _parse_requirements(path: Path, relative: str, max_bytes: int) -> list[dict[str, str]]:
    content = _read_text(path, max_bytes)
    if content is None:
        return []
    found: list[dict[str, str]] = []
    for raw_line in content.splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or line.startswith(("-", "git+", "http:", "https:")):
            continue
        line = line.split("  #", 1)[0].strip()
        match = REQUIREMENT_NAME.match(line)
        if match:
            found.append({
                "ecosystem": "python",
                "name": match.group(1),
                "declared_version": match.group(2).strip() or "unspecified",
                "source": relative,
            })
    return found


def _parse_pyproject(path: Path, relative: str, max_bytes: int) -> list[dict[str, str]]:
    content = _read_text(path, max_bytes)
    if content is None:
        return []
    try:
        data = tomllib.loads(content)
    except (tomllib.TOMLDecodeError, ValueError):
        return []

    found: list[dict[str, str]] = []
    project = data.get("project", {})
    for item in project.get("dependencies", []) if isinstance(project, dict) else []:
        if isinstance(item, str):
            match = PEP508_NAME.match(item)
            if match:
                found.append({
                    "ecosystem": "python",
                    "name": match.group(1),
                    "declared_version": item[match.end():].strip() or "unspecified",
                    "source": relative,
                })
    optional = project.get("optional-dependencies", {}) if isinstance(project, dict) else {}
    if isinstance(optional, dict):
        for group, items in optional.items():
            if isinstance(items, list):
                for item in items:
                    if isinstance(item, str):
                        match = PEP508_NAME.match(item)
                        if match:
                            found.append({
                                "ecosystem": "python",
                                "name": match.group(1),
                                "declared_version": item[match.end():].strip() or "unspecified",
                                "source": relative + f" [optional:{group}]",
                            })

    poetry = data.get("tool", {}).get("poetry", {}) if isinstance(data.get("tool"), dict) else {}
    poetry_deps = poetry.get("dependencies", {}) if isinstance(poetry, dict) else {}
    if isinstance(poetry_deps, dict):
        for name, spec in poetry_deps.items():
            if name.lower() == "python":
                continue
            version = spec if isinstance(spec, str) else json.dumps(spec, sort_keys=True)
            found.append({
                "ecosystem": "python",
                "name": str(name),
                "declared_version": version,
                "source": relative,
            })
    return found


def _parse_package_json(path: Path, relative: str, max_bytes: int) -> tuple[list[dict[str, str]], list[str]]:
    content = _read_text(path, max_bytes)
    if content is None:
        return [], []
    try:
        data = json.loads(content)
    except (json.JSONDecodeError, TypeError):
        return [], []
    if not isinstance(data, dict):
        return [], []

    found: list[dict[str, str]] = []
    for section in ("dependencies", "devDependencies", "optionalDependencies", "peerDependencies"):
        values = data.get(section, {})
        if isinstance(values, dict):
            for name, version in values.items():
                found.append({
                    "ecosystem": "npm",
                    "name": str(name),
                    "declared_version": str(version),
                    "source": relative + f" [{section}]",
                })

    scripts = data.get("scripts", {})
    test_commands = []
    if isinstance(scripts, dict) and isinstance(scripts.get("test"), str):
        test_commands.append(f"npm test (script: {scripts['test']})")
    return found, test_commands



def _parse_lockfile(path: Path, relative: str, max_bytes: int) -> list[dict[str, str]]:
    """Read resolved package versions from supported lockfiles without running tooling."""
    content = _read_text(path, max_bytes)
    if content is None:
        return []

    if path.name == "package-lock.json":
        try:
            data = json.loads(content)
        except (json.JSONDecodeError, TypeError):
            return []
        if not isinstance(data, dict):
            return []
        found: list[dict[str, str]] = []
        packages = data.get("packages", {})
        if isinstance(packages, dict) and packages:
            for package_path, details in packages.items():
                if not isinstance(package_path, str) or not package_path.startswith("node_modules/"):
                    continue
                if not isinstance(details, dict) or not isinstance(details.get("version"), str):
                    continue
                name = package_path.rsplit("node_modules/", 1)[-1]
                if name:
                    found.append({
                        "ecosystem": "npm",
                        "name": name,
                        "resolved_version": details["version"],
                        "lockfile": relative,
                    })
        else:
            # npm lockfile v1 stores a nested dependencies tree instead of a packages map.
            pending = [data.get("dependencies", {})]
            while pending:
                dependencies = pending.pop()
                if not isinstance(dependencies, dict):
                    continue
                for name, details in dependencies.items():
                    if not isinstance(name, str) or not isinstance(details, dict):
                        continue
                    version = details.get("version")
                    if isinstance(version, str):
                        found.append({
                            "ecosystem": "npm",
                            "name": name,
                            "resolved_version": version,
                            "lockfile": relative,
                        })
                    nested = details.get("dependencies")
                    if isinstance(nested, dict):
                        pending.append(nested)
        return found

    try:
        data = tomllib.loads(content)
    except (tomllib.TOMLDecodeError, ValueError):
        return []
    packages = data.get("package", [])
    if not isinstance(packages, list):
        return []

    found = []
    for package in packages:
        if not isinstance(package, dict):
            continue
        name, version = package.get("name"), package.get("version")
        if isinstance(name, str) and isinstance(version, str):
            found.append({
                "ecosystem": "python",
                "name": name,
                "resolved_version": version,
                "lockfile": relative,
            })
    return found

def scan_repository(root: str | Path, *, max_files: int = 10000, max_file_bytes: int = 1_000_000) -> dict[str, Any]:
    """Read repository metadata and manifests only. Never imports or executes project code."""
    base = Path(root).expanduser().resolve()
    if not base.exists() or not base.is_dir():
        raise ValueError("Repository path must point to an existing directory.")
    if max_files < 1 or max_file_bytes < 1:
        raise ValueError("Scan limits must be positive integers.")

    file_count = 0
    truncated = False
    languages: set[str] = set()
    manifests: list[str] = []
    lockfiles: list[str] = []
    resolved_dependencies: list[dict[str, str]] = []
    workflows: list[str] = []
    test_configs: list[str] = []
    dependencies: list[dict[str, str]] = []
    discovered_tests: list[str] = []

    for current, dirs, filenames in os.walk(base, topdown=True, followlinks=False):
        current_path = Path(current)
        dirs[:] = [
            name for name in dirs
            if name not in IGNORED_DIRS and not (current_path / name).is_symlink()
        ]
        for filename in filenames:
            path = current_path / filename
            if path.is_symlink() or not path.is_file():
                continue
            file_count += 1
            if file_count > max_files:
                truncated = True
                break
            relative = path.relative_to(base).as_posix()
            language = SOURCE_EXTENSIONS.get(path.suffix.lower())
            if language:
                languages.add(language)

            if filename == "requirements.txt" or (filename.startswith("requirements-") and filename.endswith(".txt")):
                manifests.append(relative)
                dependencies.extend(_parse_requirements(path, relative, max_file_bytes))
            elif filename == "pyproject.toml":
                manifests.append(relative)
                dependencies.extend(_parse_pyproject(path, relative, max_file_bytes))
                try:
                    pyproject = tomllib.loads(_read_text(path, max_file_bytes) or "")
                    if "pytest" in pyproject.get("tool", {}):
                        test_configs.append(relative + " [pytest]")
                    if "tox" in pyproject.get("tool", {}):
                        test_configs.append(relative + " [tox]")
                except (tomllib.TOMLDecodeError, ValueError):
                    pass
            elif filename == "package.json":
                manifests.append(relative)
                found, tests = _parse_package_json(path, relative, max_file_bytes)
                dependencies.extend(found)
                discovered_tests.extend(tests)
            elif filename in {"package-lock.json", "uv.lock", "poetry.lock"}:
                lockfiles.append(relative)
                resolved_dependencies.extend(_parse_lockfile(path, relative, max_file_bytes))
            elif filename in {"pytest.ini", "tox.ini", "jest.config.js", "jest.config.ts", "vitest.config.js", "vitest.config.ts"}:
                test_configs.append(relative)
            elif filename in {"pytest.yml", "pytest.yaml"}:
                test_configs.append(relative)
            if relative.startswith(".github/workflows/") and path.suffix.lower() in {".yml", ".yaml"}:
                workflows.append(relative)
        if truncated:
            break

    unique_dependencies: dict[tuple[str, str, str, str], dict[str, str]] = {}
    for item in dependencies:
        key = (item["ecosystem"], item["name"].lower(), item["declared_version"], item["source"])
        unique_dependencies[key] = item

    annotated_resolved_dependencies = annotate_dependency_scope(
        resolved_dependencies, list(unique_dependencies.values()), inventory_truncated=truncated
    )

    return {
        "repository": base.name,
        "scanned_at": datetime.now(timezone.utc).isoformat(),
        "scan_mode": "read-only-manifest-inventory",
        "files_inspected": min(file_count, max_files),
        "truncated": truncated,
        "languages": sorted(languages),
        "manifests": sorted(set(manifests)),
        "lockfiles": sorted(set(lockfiles)),
        "resolved_dependency_count": len(resolved_dependencies),
        "resolved_dependencies": sorted(annotated_resolved_dependencies, key=lambda item: (item["ecosystem"], item["name"].lower(), item["resolved_version"], item["lockfile"])),
        "dependency_count": len(unique_dependencies),
        "dependencies": sorted(unique_dependencies.values(), key=lambda item: (item["ecosystem"], item["name"].lower(), item["source"])),
        "test_configuration": sorted(set(test_configs + discovered_tests)),
        "ci_workflows": sorted(set(workflows)),
        "limitations": [
            "This scan reads filenames and selected manifests only; it does not execute repository code.",
            "Lockfile versions are recorded as resolved versions; direct scope is reported only when a supported scanned manifest declares the package. Absence from manifests does not prove transitivity.",
            "It does not prove that discovered test commands are safe or that tests pass.",
            "Unsupported manifest formats, workspace declarations, aliases, and dependencies declared indirectly may be missed; unresolved scope remains explicitly unknown.",
        ],
    }
