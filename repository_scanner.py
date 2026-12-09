from __future__ import annotations

import configparser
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
    ".turbo", ".parcel-cache", ".cache", "target", "vendor",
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
REQUIREMENT_NAME = re.compile(
    r"^\s*([A-Za-z0-9][A-Za-z0-9._-]*(?:\[[A-Za-z0-9_,.\-]+\])?)\s*(.*)$"
)
PEP508_NAME = re.compile(r"^\s*([A-Za-z0-9][A-Za-z0-9._-]*)")
PYPROJECT_LOCKFILES = {"uv.lock", "poetry.lock", "pdm.lock"}
NODE_LOCKFILES = {"package-lock.json", "npm-shrinkwrap.json", "yarn.lock", "pnpm-lock.yaml"}
SUPPORTED_MANIFEST_NAMES = {
    "pyproject.toml", "setup.cfg", "setup.py", "Pipfile",
    "package.json",
}
UNSUPPORTED_MANIFEST_NAMES = {
    "pom.xml", "build.gradle", "build.gradle.kts", "Cargo.toml", "go.mod",
    "composer.json", "Gemfile", "requirements.lock",
}
MAX_DEPENDENCY_ITEMS = 5000
MAX_RESOLVED_ITEMS = 10000
MAX_EVIDENCE_ITEMS = 500


def _read_text(path: Path, max_bytes: int) -> str | None:
    try:
        if path.stat().st_size > max_bytes:
            return None
        return path.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError):
        return None


def _bounded_append(target: list, item: Any, limit: int, incomplete: list[str], label: str) -> None:
    if len(target) < limit:
        target.append(item)
    elif label not in incomplete:
        incomplete.append(label)


def _clean_requirement_line(raw_line: str) -> str | None:
    line = raw_line.strip()
    if not line or line.startswith("#"):
        return None
    # requirements.txt continuations are handled by caller; here strip inline comments.
    if " #" in line:
        line = line.split(" #", 1)[0].strip()
    return line or None


def _parse_requirements(path: Path, relative: str, max_bytes: int) -> tuple[list[dict[str, str]], list[dict[str, str]]]:
    content = _read_text(path, max_bytes)
    if content is None:
        return [], [{"source": relative, "reason": "file could not be read or exceeded size limit"}]

    found: list[dict[str, str]] = []
    incomplete: list[dict[str, str]] = []
    logical_lines: list[str] = []
    current = ""
    for raw in content.splitlines():
        stripped = raw.rstrip()
        if not stripped.strip() or stripped.lstrip().startswith("#"):
            if current:
                logical_lines.append(current)
                current = ""
            logical_lines.append(stripped)
            continue
        if current:
            current += " " + stripped.lstrip()
        else:
            current = stripped
        if current.endswith("\\"):
            current = current[:-1].rstrip()
            continue
        logical_lines.append(current)
        current = ""
    if current:
        logical_lines.append(current)

    for raw_line in logical_lines:
        line = _clean_requirement_line(raw_line)
        if not line:
            continue
        lower = line.lower()
        if lower.startswith(("-r ", "--requirement ", "-c ", "--constraint ")):
            incomplete.append({"source": relative, "reason": f"references another file: {line.split()[0]} (not recursively resolved)"})
            continue
        if lower.startswith(("--", "-f ", "--find-links", "-i ", "--index-url", "--extra-index-url", "--trusted-host")):
            continue
        if lower.startswith(("-e ", "--editable ")):
            incomplete.append({"source": relative, "reason": "editable/VCS requirement not parsed as a package version"})
            continue
        if "://" in line or line.startswith("git+"):
            incomplete.append({"source": relative, "reason": "URL/VCS requirement not parsed as a registry package"})
            continue
        if line.startswith(".") or line.startswith("/"):
            incomplete.append({"source": relative, "reason": "local path requirement not parsed"})
            continue

        # Strip environment markers for name/version extraction, keep marker as evidence.
        marker = ""
        req_part = line
        if ";" in line:
            req_part, marker = line.split(";", 1)
            req_part = req_part.strip()
            marker = marker.strip()

        match = REQUIREMENT_NAME.match(req_part)
        if not match:
            incomplete.append({"source": relative, "reason": f"unrecognized requirement format: {raw_line.strip()[:120]}"})
            continue
        name = match.group(1)
        version = match.group(2).strip() or "unspecified"
        if marker:
            version = f"{version}; marker={marker}" if version != "unspecified" else f"unspecified; marker={marker}"
        found.append({
            "ecosystem": "python",
            "name": name,
            "declared_version": version,
            "source": relative,
        })
    return found, incomplete


def _parse_pep508_dep(item: str, relative: str, section: str | None = None) -> dict[str, str] | None:
    match = PEP508_NAME.match(item)
    if not match:
        return None
    source = relative if not section else f"{relative} [{section}]"
    return {
        "ecosystem": "python",
        "name": match.group(1),
        "declared_version": item[match.end():].strip() or "unspecified",
        "source": source,
    }


def _parse_pyproject(path: Path, relative: str, max_bytes: int) -> tuple[list[dict[str, str]], list[dict[str, str]], list[str], list[dict[str, str]]]:
    content = _read_text(path, max_bytes)
    if content is None:
        return [], [{"source": relative, "reason": "file could not be read or exceeded size limit"}], [], []
    try:
        data = tomllib.loads(content)
    except (tomllib.TOMLDecodeError, ValueError) as exc:
        return [], [{"source": relative, "reason": f"TOML parse error: {type(exc).__name__}"}], [], []

    found: list[dict[str, str]] = []
    incomplete: list[dict[str, str]] = []
    test_configs: list[str] = []
    workspaces: list[dict[str, str]] = []

    project = data.get("project", {})
    if isinstance(project, dict):
        for item in project.get("dependencies", []) or []:
            if isinstance(item, str):
                dep = _parse_pep508_dep(item, relative)
                if dep:
                    found.append(dep)
                else:
                    incomplete.append({"source": relative, "reason": f"unrecognized PEP 508 dependency: {item[:120]}"})
            else:
                incomplete.append({"source": relative, "reason": "non-string project dependency entry"})
        optional = project.get("optional-dependencies", {})
        if isinstance(optional, dict):
            for group, items in optional.items():
                if not isinstance(items, list):
                    incomplete.append({"source": relative, "reason": f"optional-dependencies[{group}] is not a list"})
                    continue
                for item in items:
                    if isinstance(item, str):
                        dep = _parse_pep508_dep(item, relative, f"optional:{group}")
                        if dep:
                            found.append(dep)
                        else:
                            incomplete.append({"source": relative, "reason": f"unrecognized optional dependency: {item[:120]}"})
                    else:
                        incomplete.append({"source": relative, "reason": f"non-string optional dependency in {group}"})

    tool = data.get("tool", {}) if isinstance(data.get("tool"), dict) else {}

    # PEP 735 dependency groups
    dep_groups = data.get("dependency-groups", {})
    if isinstance(dep_groups, dict):
        for group, items in dep_groups.items():
            if not isinstance(items, list):
                incomplete.append({"source": relative, "reason": f"dependency-groups[{group}] is not a list"})
                continue
            for item in items:
                if isinstance(item, str):
                    dep = _parse_pep508_dep(item, relative, f"dependency-group:{group}")
                    if dep:
                        found.append(dep)
                    else:
                        incomplete.append({"source": relative, "reason": f"unrecognized dependency-group entry: {item[:120]}"})
                elif isinstance(item, dict) and "include-group" in item:
                    incomplete.append({"source": relative, "reason": f"dependency-group include-group in {group} not expanded"})
                else:
                    incomplete.append({"source": relative, "reason": f"unsupported dependency-group entry in {group}"})

    poetry = tool.get("poetry", {}) if isinstance(tool.get("poetry"), dict) else {}
    poetry_deps = poetry.get("dependencies", {}) if isinstance(poetry, dict) else {}
    if isinstance(poetry_deps, dict):
        for name, spec in poetry_deps.items():
            if str(name).lower() == "python":
                continue
            version = spec if isinstance(spec, str) else json.dumps(spec, sort_keys=True)
            found.append({
                "ecosystem": "python",
                "name": str(name),
                "declared_version": version,
                "source": relative + " [poetry.dependencies]",
            })
    poetry_groups = poetry.get("group", {}) if isinstance(poetry, dict) else {}
    if isinstance(poetry_groups, dict):
        for group, group_data in poetry_groups.items():
            deps = group_data.get("dependencies", {}) if isinstance(group_data, dict) else {}
            if isinstance(deps, dict):
                for name, spec in deps.items():
                    if str(name).lower() == "python":
                        continue
                    version = spec if isinstance(spec, str) else json.dumps(spec, sort_keys=True)
                    found.append({
                        "ecosystem": "python",
                        "name": str(name),
                        "declared_version": version,
                        "source": relative + f" [poetry.group.{group}]",
                    })

    # Workspace detection
    uv_workspace = tool.get("uv", {}).get("workspace", {}) if isinstance(tool.get("uv"), dict) else {}
    if isinstance(uv_workspace, dict) and uv_workspace:
        members = uv_workspace.get("members", [])
        if isinstance(members, list):
            for member in members:
                if isinstance(member, str):
                    workspaces.append({"type": "uv-workspace", "pattern": member, "source": relative})
    poetry_packages = poetry.get("packages", []) if isinstance(poetry, dict) else []
    if isinstance(poetry_packages, list) and len(poetry_packages) > 1:
        for pkg in poetry_packages:
            if isinstance(pkg, dict) and isinstance(pkg.get("include"), str):
                workspaces.append({"type": "poetry-packages", "pattern": pkg["include"], "source": relative})

    build_system = data.get("build-system", {})
    if isinstance(build_system, dict):
        requires = build_system.get("requires", [])
        if isinstance(requires, list):
            for item in requires:
                if isinstance(item, str):
                    dep = _parse_pep508_dep(item, relative, "build-system")
                    if dep:
                        found.append(dep)

    if "pytest" in tool or "pytest" in data.get("tool", {}):
        if "pytest" in tool:
            test_configs.append(relative + " [pytest]")
    if "tox" in tool:
        test_configs.append(relative + " [tox]")
    if "coverage" in tool:
        test_configs.append(relative + " [coverage]")

    return found, incomplete, test_configs, workspaces


def _parse_setup_cfg(path: Path, relative: str, max_bytes: int) -> tuple[list[dict[str, str]], list[dict[str, str]]]:
    content = _read_text(path, max_bytes)
    if content is None:
        return [], [{"source": relative, "reason": "file could not be read or exceeded size limit"}]
    parser = configparser.ConfigParser()
    try:
        parser.read_string(content)
    except (configparser.Error, ValueError) as exc:
        return [], [{"source": relative, "reason": f"setup.cfg parse error: {type(exc).__name__}"}]

    found: list[dict[str, str]] = []
    incomplete: list[dict[str, str]] = []
    install_requires = parser.get("options", "install_requires", fallback="")
    for raw in install_requires.splitlines():
        line = _clean_requirement_line(raw)
        if not line:
            continue
        req_part = line.split(";", 1)[0].strip()
        match = REQUIREMENT_NAME.match(req_part)
        if match:
            version = match.group(2).strip() or "unspecified"
            if ";" in line:
                version = f"{version}; marker={line.split(';',1)[1].strip()}" if version != "unspecified" else f"unspecified; marker={line.split(';',1)[1].strip()}"
            found.append({"ecosystem": "python", "name": match.group(1), "declared_version": version, "source": relative})
        else:
            incomplete.append({"source": relative, "reason": f"unrecognized install_requires entry: {raw.strip()[:120]}"})

    if parser.has_section("options.extras_require"):
        for group, value in parser.items("options.extras_require"):
            for raw in value.splitlines():
                line = _clean_requirement_line(raw)
                if not line:
                    continue
                req_part = line.split(";", 1)[0].strip()
                match = REQUIREMENT_NAME.match(req_part)
                if match:
                    version = match.group(2).strip() or "unspecified"
                    found.append({
                        "ecosystem": "python", "name": match.group(1), "declared_version": version,
                        "source": relative + f" [extras:{group}]",
                    })
                else:
                    incomplete.append({"source": relative, "reason": f"unrecognized extras_require entry: {raw.strip()[:120]}"})
    return found, incomplete


def _parse_pipfile(path: Path, relative: str, max_bytes: int) -> tuple[list[dict[str, str]], list[dict[str, str]]]:
    content = _read_text(path, max_bytes)
    if content is None:
        return [], [{"source": relative, "reason": "file could not be read or exceeded size limit"}]
    try:
        data = tomllib.loads(content)
    except (tomllib.TOMLDecodeError, ValueError) as exc:
        return [], [{"source": relative, "reason": f"Pipfile parse error: {type(exc).__name__}"}]
    found: list[dict[str, str]] = []
    for section, label in (("packages", "packages"), ("dev-packages", "dev-packages")):
        deps = data.get(section, {})
        if isinstance(deps, dict):
            for name, spec in deps.items():
                version = spec if isinstance(spec, str) else json.dumps(spec, sort_keys=True)
                found.append({
                    "ecosystem": "python", "name": str(name), "declared_version": version,
                    "source": relative + f" [{label}]",
                })
    return found, []


def _parse_package_json(path: Path, relative: str, max_bytes: int) -> tuple[list[dict[str, str]], list[str], list[dict[str, str]], list[dict[str, str]]]:
    content = _read_text(path, max_bytes)
    if content is None:
        return [], [], [], [{"source": relative, "reason": "file could not be read or exceeded size limit"}]
    try:
        data = json.loads(content)
    except (json.JSONDecodeError, TypeError) as exc:
        return [], [], [], [{"source": relative, "reason": f"JSON parse error: {type(exc).__name__}"}]
    if not isinstance(data, dict):
        return [], [], [], [{"source": relative, "reason": "package.json root is not an object"}]

    found: list[dict[str, str]] = []
    workspaces: list[dict[str, str]] = []
    incomplete: list[dict[str, str]] = []

    for section in ("dependencies", "devDependencies", "optionalDependencies", "peerDependencies"):
        values = data.get(section, {})
        if values is None:
            continue
        if not isinstance(values, dict):
            incomplete.append({"source": relative, "reason": f"{section} is not an object"})
            continue
        for name, version in values.items():
            if not isinstance(name, str):
                incomplete.append({"source": relative, "reason": f"non-string dependency name in {section}"})
                continue
            found.append({
                "ecosystem": "npm",
                "name": name,
                "declared_version": str(version),
                "source": relative + f" [{section}]",
            })

    scripts = data.get("scripts", {})
    test_commands = []
    if isinstance(scripts, dict):
        test_script = scripts.get("test")
        if isinstance(test_script, str) and test_script.strip():
            test_commands.append(f"npm test (script: {test_script})")
        for key in ("lint", "typecheck", "check"):
            if isinstance(scripts.get(key), str):
                test_commands.append(f"npm run {key} (script: {scripts[key]})")

    ws = data.get("workspaces")
    if isinstance(ws, list):
        for item in ws:
            if isinstance(item, str):
                workspaces.append({"type": "npm-workspaces", "pattern": item, "source": relative})
    elif isinstance(ws, dict):
        packages = ws.get("packages", [])
        if isinstance(packages, list):
            for item in packages:
                if isinstance(item, str):
                    workspaces.append({"type": "npm-workspaces", "pattern": item, "source": relative})
    elif ws is not None:
        incomplete.append({"source": relative, "reason": "workspaces field has unsupported format"})

    if "overrides" in data or "resolutions" in data:
        incomplete.append({"source": relative, "reason": "overrides/resolutions present; effective versions may differ from declarations"})

    return found, test_commands, workspaces, incomplete


def _parse_package_lock(path: Path, relative: str, max_bytes: int) -> tuple[list[dict[str, str]], list[dict[str, str]]]:
    content = _read_text(path, max_bytes)
    if content is None:
        return [], [{"source": relative, "reason": "file could not be read or exceeded size limit"}]
    try:
        data = json.loads(content)
    except (json.JSONDecodeError, TypeError) as exc:
        return [], [{"source": relative, "reason": f"JSON parse error: {type(exc).__name__}"}]
    if not isinstance(data, dict):
        return [], [{"source": relative, "reason": "lockfile root is not an object"}]

    found: list[dict[str, str]] = []
    incomplete: list[dict[str, str]] = []
    packages = data.get("packages")
    if isinstance(packages, dict) and packages:
        root = packages.get("", {}) if isinstance(packages.get(""), dict) else {}
        root_deps: set[str] = set()
        for section in ("dependencies", "devDependencies", "optionalDependencies", "peerDependencies"):
            vals = root.get(section, {})
            if isinstance(vals, dict):
                root_deps.update(str(k) for k in vals.keys())

        for package_path, details in packages.items():
            if not isinstance(package_path, str) or not package_path.startswith("node_modules/"):
                continue
            if not isinstance(details, dict):
                continue
            version = details.get("version")
            if not isinstance(version, str) or not version:
                continue
            name = package_path.rsplit("node_modules/", 1)[-1]
            if not name:
                continue
            # Skip local/workspace link entries
            if details.get("link") is True:
                continue
            entry: dict[str, str] = {
                "ecosystem": "npm",
                "name": name,
                "resolved_version": version,
                "lockfile": relative,
            }
            if details.get("dev") is True:
                entry["dependency_kind"] = "dev"
            elif details.get("optional") is True:
                entry["dependency_kind"] = "optional"
            elif details.get("peer") is True:
                entry["dependency_kind"] = "peer"
            else:
                entry["dependency_kind"] = "runtime"
            # Evidence for directness from lockfile graph (root deps)
            if name in root_deps:
                entry["lockfile_direct"] = "true"
            found.append(entry)
        return found, incomplete

    # npm lockfile v1
    pending = [data.get("dependencies", {})]
    depth_map: list[int] = [0]
    while pending:
        dependencies = pending.pop()
        depth = depth_map.pop()
        if not isinstance(dependencies, dict):
            continue
        for name, details in dependencies.items():
            if not isinstance(name, str) or not isinstance(details, dict):
                continue
            version = details.get("version")
            if isinstance(version, str) and version:
                entry = {
                    "ecosystem": "npm",
                    "name": name,
                    "resolved_version": version,
                    "lockfile": relative,
                    "dependency_kind": "dev" if details.get("dev") is True else "runtime",
                }
                if depth == 0:
                    entry["lockfile_direct"] = "true"
                else:
                    entry["lockfile_transitive_evidence"] = "nested-in-lockfile-v1"
                found.append(entry)
            nested = details.get("dependencies")
            if isinstance(nested, dict):
                pending.append(nested)
                depth_map.append(depth + 1)
    return found, incomplete


def _parse_yarn_lock(path: Path, relative: str, max_bytes: int) -> tuple[list[dict[str, str]], list[dict[str, str]]]:
    content = _read_text(path, max_bytes)
    if content is None:
        return [], [{"source": relative, "reason": "file could not be read or exceeded size limit"}]
    # Yarn v1/v2 have different formats. Parse conservatively: extract "name@...": version "x.y.z"
    found: list[dict[str, str]] = []
    incomplete: list[dict[str, str]] = []
    # Yarn berry (v2+) starts with __metadata or has "resolution:" fields
    is_berry = content.lstrip().startswith("__metadata:") or "\nresolution:" in content
    if is_berry:
        # Conservative berry parsing
        current_keys: list[str] = []
        current_version: str | None = None
        for line in content.splitlines():
            if not line.strip() or line.lstrip().startswith("#"):
                continue
            if not line.startswith(" ") and line.rstrip().endswith(":"):
                # Flush previous
                if current_keys and current_version:
                    for key in current_keys:
                        name = _yarn_key_name(key)
                        if name:
                            found.append({"ecosystem": "npm", "name": name, "resolved_version": current_version, "lockfile": relative})
                raw_key = line.rstrip()[:-1].strip().strip('"').strip("'")
                # May be comma separated descriptors
                current_keys = [k.strip().strip('"').strip("'") for k in raw_key.split(",")]
                current_version = None
            elif line.startswith("  version:") or line.startswith("  version "):
                m = re.search(r'version[: ]+["\']?([^"\']+)["\']?', line)
                if m:
                    current_version = m.group(1).strip()
        if current_keys and current_version:
            for key in current_keys:
                name = _yarn_key_name(key)
                if name:
                    found.append({"ecosystem": "npm", "name": name, "resolved_version": current_version, "lockfile": relative})
        if not found:
            incomplete.append({"source": relative, "reason": "yarn berry lockfile detected but no entries could be parsed safely"})
        else:
            incomplete.append({"source": relative, "reason": "yarn berry lockfile parsed conservatively; dependency kind/directness not inferred"})
        return found, incomplete

    # Yarn v1
    block_keys: list[str] = []
    block_version: str | None = None
    for line in content.splitlines():
        if line.startswith("#") or not line.strip():
            continue
        if not line.startswith(" "):
            if block_keys and block_version:
                for key in block_keys:
                    name = _yarn_key_name(key)
                    if name:
                        found.append({"ecosystem": "npm", "name": name, "resolved_version": block_version, "lockfile": relative})
            header = line.rstrip().rstrip(":")
            block_keys = [k.strip().strip('"').strip("'") for k in header.split(",")]
            block_version = None
            continue
        m = re.match(r'\s+version\s+"([^"]+)"', line)
        if m:
            block_version = m.group(1)
    if block_keys and block_version:
        for key in block_keys:
            name = _yarn_key_name(key)
            if name:
                found.append({"ecosystem": "npm", "name": name, "resolved_version": block_version, "lockfile": relative})
    if not found and content.strip():
        incomplete.append({"source": relative, "reason": "yarn.lock present but no entries could be parsed"})
    else:
        incomplete.append({"source": relative, "reason": "yarn.lock parsed conservatively; direct/transitive classification not inferred from yarn v1 lockfile alone"})
    return found, incomplete


def _yarn_key_name(key: str) -> str | None:
    key = key.strip().strip('"').strip("'")
    if not key:
        return None
    # @scope/name@version or name@version
    if key.startswith("@"):
        m = re.match(r"(@[^/]+/[^@]+)@", key)
        return m.group(1) if m else None
    m = re.match(r"([^@]+)@", key)
    return m.group(1) if m else None


def _parse_pnpm_lock(path: Path, relative: str, max_bytes: int) -> tuple[list[dict[str, str]], list[dict[str, str]]]:
    content = _read_text(path, max_bytes)
    if content is None:
        return [], [{"source": relative, "reason": "file could not be read or exceeded size limit"}]
    # Parse without requiring yaml dependency beyond stdlib? pyyaml is installed, but keep optional.
    found: list[dict[str, str]] = []
    incomplete: list[dict[str, str]] = []
    try:
        import yaml  # type: ignore
    except Exception:
        incomplete.append({"source": relative, "reason": "pnpm-lock.yaml detected but PyYAML unavailable; lockfile not parsed"})
        return found, incomplete
    try:
        data = yaml.safe_load(content)
    except Exception as exc:
        return [], [{"source": relative, "reason": f"pnpm-lock.yaml parse error: {type(exc).__name__}"}]
    if not isinstance(data, dict):
        return [], [{"source": relative, "reason": "pnpm-lock.yaml root is not a mapping"}]

    packages = data.get("packages", {})
    if isinstance(packages, dict):
        for key, details in packages.items():
            if not isinstance(key, str):
                continue
            # keys like /@scope/name@1.2.3 or /name@1.2.3(peer...) or @scope/name@1.2.3
            clean = key.lstrip("/")
            # strip peer suffix in parens
            clean = re.sub(r"\(.*\)$", "", clean)
            # split name and version
            if clean.startswith("@"):
                m = re.match(r"(@[^/]+/[^@]+)@(.+)", clean)
            else:
                m = re.match(r"([^@]+)@(.+)", clean)
            if not m:
                continue
            name, version = m.group(1), m.group(2)
            entry: dict[str, str] = {
                "ecosystem": "npm", "name": name, "resolved_version": version, "lockfile": relative,
            }
            if isinstance(details, dict) and details.get("dev") is True:
                entry["dependency_kind"] = "dev"
            found.append(entry)
    if not found:
        incomplete.append({"source": relative, "reason": "pnpm-lock.yaml detected but no package entries parsed"})
    else:
        incomplete.append({"source": relative, "reason": "pnpm-lock.yaml parsed conservatively; direct/transitive classification not inferred without importer evidence"})
    return found, incomplete


def _parse_python_lock(path: Path, relative: str, max_bytes: int) -> tuple[list[dict[str, str]], list[dict[str, str]]]:
    content = _read_text(path, max_bytes)
    if content is None:
        return [], [{"source": relative, "reason": "file could not be read or exceeded size limit"}]
    try:
        data = tomllib.loads(content)
    except (tomllib.TOMLDecodeError, ValueError) as exc:
        return [], [{"source": relative, "reason": f"TOML parse error: {type(exc).__name__}"}]
    packages = data.get("package", [])
    if not isinstance(packages, list):
        return [], [{"source": relative, "reason": "lockfile has no package list"}]

    found = []
    for package in packages:
        if not isinstance(package, dict):
            continue
        name, version = package.get("name"), package.get("version")
        if isinstance(name, str) and isinstance(version, str):
            entry = {"ecosystem": "python", "name": name, "resolved_version": version, "lockfile": relative}
            # Poetry lock may include category/groups; uv has source/sdist/wheels but not direct marker reliably
            category = package.get("category")
            if isinstance(category, str):
                entry["dependency_kind"] = "dev" if category == "dev" else "runtime"
            groups = package.get("groups")
            if isinstance(groups, list) and groups:
                entry["dependency_groups"] = ",".join(str(g) for g in groups if isinstance(g, str))
            found.append(entry)
    return found, []


def _parse_lockfile(path: Path, relative: str, max_bytes: int) -> tuple[list[dict[str, str]], list[dict[str, str]]]:
    if path.name in {"package-lock.json", "npm-shrinkwrap.json"}:
        return _parse_package_lock(path, relative, max_bytes)
    if path.name == "yarn.lock":
        return _parse_yarn_lock(path, relative, max_bytes)
    if path.name == "pnpm-lock.yaml":
        return _parse_pnpm_lock(path, relative, max_bytes)
    if path.name in PYPROJECT_LOCKFILES or path.name == "Pipfile.lock":
        if path.name == "Pipfile.lock":
            content = _read_text(path, max_bytes)
            if content is None:
                return [], [{"source": relative, "reason": "file could not be read or exceeded size limit"}]
            try:
                data = json.loads(content)
            except (json.JSONDecodeError, TypeError) as exc:
                return [], [{"source": relative, "reason": f"JSON parse error: {type(exc).__name__}"}]
            if not isinstance(data, dict):
                return [], [{"source": relative, "reason": "Pipfile.lock root is not an object"}]
            found = []
            for section, kind in (("default", "runtime"), ("develop", "dev")):
                deps = data.get(section, {})
                if isinstance(deps, dict):
                    for name, details in deps.items():
                        if not isinstance(details, dict):
                            continue
                        version = details.get("version", "")
                        if isinstance(version, str):
                            version = version.lstrip("=")
                        else:
                            version = str(version)
                        if isinstance(name, str) and version:
                            found.append({"ecosystem": "python", "name": name, "resolved_version": version, "lockfile": relative, "dependency_kind": kind})
            return found, []
        return _parse_python_lock(path, relative, max_bytes)
    return [], [{"source": relative, "reason": "unsupported lockfile format"}]


def _detect_workspace_files(base: Path, rel: str, filename: str) -> list[dict[str, str]]:
    workspaces = []
    if filename == "pnpm-workspace.yaml":
        workspaces.append({"type": "pnpm-workspace", "pattern": "(see pnpm-workspace.yaml)", "source": rel})
    if filename == "lerna.json":
        workspaces.append({"type": "lerna", "pattern": "(see lerna.json)", "source": rel})
    if filename == "nx.json":
        workspaces.append({"type": "nx", "pattern": "(see nx.json)", "source": rel})
    if filename == "turbo.json":
        workspaces.append({"type": "turbo", "pattern": "(see turbo.json)", "source": rel})
    return workspaces


def _scan_file(path: Path, relative: str, filename: str, max_file_bytes: int):
    manifests: list[str] = []
    lockfiles: list[str] = []
    resolved_dependencies: list[dict[str, str]] = []
    dependencies: list[dict[str, str]] = []
    test_configs: list[str] = []
    discovered_tests: list[str] = []
    workspaces: list[dict[str, str]] = []
    incomplete: list[dict[str, str]] = []
    unsupported: list[dict[str, str]] = []

    lower_name = filename.lower()
    if (
        lower_name == "requirements.txt"
        or lower_name == "requirements.in"
        or (lower_name.startswith("requirements") and lower_name.endswith((".txt", ".in")))
        or (lower_name.endswith("requirements.txt") or lower_name.endswith("requirements.in"))
    ):
        manifests.append(relative)
        deps, inc = _parse_requirements(path, relative, max_file_bytes)
        dependencies.extend(deps)
        incomplete.extend(inc)
    elif filename == "pyproject.toml":
        manifests.append(relative)
        deps, inc, tests, ws = _parse_pyproject(path, relative, max_file_bytes)
        dependencies.extend(deps)
        incomplete.extend(inc)
        test_configs.extend(tests)
        workspaces.extend(ws)
    elif filename == "setup.cfg":
        manifests.append(relative)
        deps, inc = _parse_setup_cfg(path, relative, max_file_bytes)
        dependencies.extend(deps)
        incomplete.extend(inc)
    elif filename == "Pipfile":
        manifests.append(relative)
        deps, inc = _parse_pipfile(path, relative, max_file_bytes)
        dependencies.extend(deps)
        incomplete.extend(inc)
    elif filename == "setup.py":
        manifests.append(relative)
        incomplete.append({"source": relative, "reason": "setup.py detected but not statically parsed; dynamic metadata may be incomplete"})
    elif filename == "package.json":
        manifests.append(relative)
        deps, tests, ws, inc = _parse_package_json(path, relative, max_file_bytes)
        dependencies.extend(deps)
        discovered_tests.extend(tests)
        workspaces.extend(ws)
        incomplete.extend(inc)
    elif filename in NODE_LOCKFILES or filename in PYPROJECT_LOCKFILES or filename == "Pipfile.lock":
        lockfiles.append(relative)
        resolved, inc = _parse_lockfile(path, relative, max_file_bytes)
        resolved_dependencies.extend(resolved)
        incomplete.extend(inc)
    elif filename in {"pytest.ini", "tox.ini", "jest.config.js", "jest.config.ts", "jest.config.cjs", "jest.config.mjs",
                      "vitest.config.js", "vitest.config.ts", "vitest.config.mjs", "playwright.config.ts", "playwright.config.js"}:
        test_configs.append(relative)
    elif filename == "conftest.py":
        test_configs.append(relative + " [pytest-conftest]")
    elif filename in {"pnpm-workspace.yaml", "lerna.json", "nx.json", "turbo.json"}:
        workspaces.extend(_detect_workspace_files(path.parent, relative, filename))
    elif filename in UNSUPPORTED_MANIFEST_NAMES:
        unsupported.append({"source": relative, "reason": f"{filename} detected but not parsed by this scanner version"})

    return manifests, lockfiles, resolved_dependencies, dependencies, test_configs, discovered_tests, workspaces, incomplete, unsupported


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
    workspaces: list[dict[str, str]] = []
    incomplete: list[dict[str, str]] = []
    unsupported: list[dict[str, str]] = []
    incomplete_labels: list[str] = []

    for current, dirs, filenames in os.walk(base, topdown=True, followlinks=False):
        current_path = Path(current)
        dirs[:] = sorted(
            name for name in dirs
            if name not in IGNORED_DIRS and not (current_path / name).is_symlink()
        )
        for filename in sorted(filenames):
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

            m, lf, res, deps, tc, dt, ws, inc, uns = _scan_file(path, relative, filename, max_file_bytes)
            manifests.extend(m)
            lockfiles.extend(lf)
            for item in res:
                _bounded_append(resolved_dependencies, item, MAX_RESOLVED_ITEMS, incomplete_labels, "resolved_dependencies")
            for item in deps:
                _bounded_append(dependencies, item, MAX_DEPENDENCY_ITEMS, incomplete_labels, "dependencies")
            test_configs.extend(tc)
            discovered_tests.extend(dt)
            workspaces.extend(ws)
            incomplete.extend(inc)
            unsupported.extend(uns)

            if relative.startswith(".github/workflows/") and path.suffix.lower() in {".yml", ".yaml"}:
                workflows.append(relative)
        if truncated:
            break

    unique_dependencies: dict[tuple[str, str, str, str], dict[str, str]] = {}
    for item in dependencies:
        key = (item["ecosystem"], item["name"].lower(), item.get("declared_version", ""), item.get("source", ""))
        unique_dependencies[key] = item

    dedup_resolved: dict[tuple[str, str, str, str], dict[str, str]] = {}
    for item in resolved_dependencies:
        key = (item["ecosystem"], item["name"].lower(), item.get("resolved_version", ""), item.get("lockfile", ""))
        if key not in dedup_resolved:
            dedup_resolved[key] = item
        else:
            # merge evidence flags conservatively
            existing = dedup_resolved[key]
            if item.get("lockfile_direct") == "true":
                existing["lockfile_direct"] = "true"

    annotated_resolved_dependencies = annotate_dependency_scope(
        list(dedup_resolved.values()),
        list(unique_dependencies.values()),
        inventory_truncated=truncated or bool(incomplete_labels),
    )

    # Bound evidence size in output
    for item in annotated_resolved_dependencies:
        evidence = item.get("manifest_evidence")
        if isinstance(evidence, list) and len(evidence) > MAX_EVIDENCE_ITEMS:
            item["manifest_evidence"] = evidence[:MAX_EVIDENCE_ITEMS]
            item["manifest_evidence_truncated"] = True

    limitations = [
        "This scan reads filenames and selected manifests only; it does not execute repository code.",
        "Lockfile versions are recorded as resolved versions; direct scope is reported only when supported evidence declares the package. Absence from manifests does not prove transitivity.",
        "Transitive classification is reported only when lockfile or manifest evidence supports it; otherwise scope remains unknown.",
        "It does not prove that discovered test commands are safe or that tests pass.",
        "Unsupported manifest formats, dynamic metadata, workspace member expansion, and dependencies declared indirectly may be missed or reported as incomplete.",
    ]
    if incomplete_labels:
        limitations.append(f"Output was bounded for safety: {', '.join(sorted(incomplete_labels))}.")

    # Deduplicate workspaces/incomplete/unsupported
    def _dedup_dicts(items: list[dict[str, str]], keys: tuple[str, ...]) -> list[dict[str, str]]:
        seen: set[tuple[str, ...]] = set()
        out = []
        for item in items:
            k = tuple(item.get(key, "") for key in keys)
            if k in seen:
                continue
            seen.add(k)
            out.append(item)
        return out

    workspaces = _dedup_dicts(workspaces, ("type", "pattern", "source"))
    incomplete = _dedup_dicts(incomplete, ("source", "reason"))
    unsupported = _dedup_dicts(unsupported, ("source", "reason"))

    return {
        "schema_version": "1.1",
        "repository": base.name,
        "scanned_at": datetime.now(timezone.utc).isoformat(),
        "scan_mode": "read-only-manifest-inventory",
        "files_inspected": min(file_count, max_files),
        "truncated": truncated,
        "languages": sorted(languages),
        "manifests": sorted(set(manifests)),
        "lockfiles": sorted(set(lockfiles)),
        "workspaces": workspaces[:MAX_EVIDENCE_ITEMS],
        "unsupported_manifests": unsupported[:MAX_EVIDENCE_ITEMS],
        "incomplete": incomplete[:MAX_EVIDENCE_ITEMS],
        "resolved_dependency_count": len(dedup_resolved),
        "resolved_dependencies": sorted(
            annotated_resolved_dependencies,
            key=lambda item: (item.get("ecosystem", ""), item.get("name", "").lower(), item.get("resolved_version", ""), item.get("lockfile", "")),
        ),
        "dependency_count": len(unique_dependencies),
        "dependencies": sorted(
            unique_dependencies.values(),
            key=lambda item: (item.get("ecosystem", ""), item.get("name", "").lower(), item.get("source", "")),
        ),
        "test_configuration": sorted(set(test_configs + discovered_tests)),
        "ci_workflows": sorted(set(workflows)),
        "limitations": limitations,
    }