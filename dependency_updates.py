from __future__ import annotations

import json
import re
from typing import Any
from urllib.error import HTTPError, URLError
from urllib.parse import quote
from urllib.request import Request, urlopen

from packaging.version import InvalidVersion, Version


MAX_RESPONSE_BYTES = 2_000_000
DEFAULT_TIMEOUT_SECONDS = 6


def _fetch_json(url: str, timeout: float = DEFAULT_TIMEOUT_SECONDS) -> dict[str, Any]:
    request = Request(
        url,
        headers={
            "Accept": "application/json",
            "User-Agent": "PatchPilot-Dependency-Inventory/0.1",
        },
    )
    with urlopen(request, timeout=timeout) as response:
        payload = response.read(MAX_RESPONSE_BYTES + 1)
    if len(payload) > MAX_RESPONSE_BYTES:
        raise ValueError("Registry response exceeded the 2 MB safety limit.")
    data = json.loads(payload.decode("utf-8"))
    if not isinstance(data, dict):
        raise ValueError("Registry returned an unexpected response.")
    return data


def _stable_pypi_version(metadata: dict[str, Any]) -> str | None:
    releases = metadata.get("releases", {})
    candidates: list[Version] = []
    if isinstance(releases, dict):
        for raw_version, files in releases.items():
            try:
                parsed = Version(str(raw_version))
            except InvalidVersion:
                continue
            if parsed.is_prerelease or parsed.is_devrelease:
                continue
            if not isinstance(files, list) or not files or all(
                isinstance(item, dict) and item.get("yanked") is True for item in files
            ):
                continue
            candidates.append(parsed)
    if isinstance(releases, dict):
        return str(max(candidates)) if candidates else None
    info = metadata.get("info", {})
    fallback = info.get("version") if isinstance(info, dict) else None
    if isinstance(fallback, str):
        try:
            parsed = Version(fallback)
            if not parsed.is_prerelease and not parsed.is_devrelease:
                return str(parsed)
        except InvalidVersion:
            pass
    return None


def _registry_latest(ecosystem: str, name: str) -> tuple[str | None, str]:
    if ecosystem == "python":
        normalized = re.sub(r"[-_.]+", "-", name).lower()
        url = f"https://pypi.org/pypi/{quote(normalized, safe='-')}/json"
        metadata = _fetch_json(url)
        latest = _stable_pypi_version(metadata)
        if latest is None:
            raise ValueError("No stable release was found on PyPI.")
        return latest, "pypi.org"

    if ecosystem == "npm":
        url = f"https://registry.npmjs.org/{quote(name, safe='@')}"
        metadata = _fetch_json(url)
        tags = metadata.get("dist-tags", {})
        latest = tags.get("latest") if isinstance(tags, dict) else None
        if isinstance(latest, str):
            try:
                parsed_latest = Version(latest.lstrip("v"))
                if not parsed_latest.is_prerelease and not parsed_latest.is_devrelease:
                    return latest, "registry.npmjs.org"
            except InvalidVersion:
                pass
        versions = metadata.get("versions", {})
        stable_versions: list[Version] = []
        if isinstance(versions, dict):
            for raw_version in versions:
                try:
                    parsed = Version(str(raw_version).lstrip("v"))
                except InvalidVersion:
                    continue
                if not parsed.is_prerelease and not parsed.is_devrelease:
                    stable_versions.append(parsed)
        if stable_versions:
            return str(max(stable_versions)), "registry.npmjs.org"
        raise ValueError("npm registry did not provide a stable release version.")

    raise ValueError("Unsupported package ecosystem.")


def check_dependency_updates(
    resolved_dependencies: list[dict[str, str]],
    *,
    max_checks: int = 100,
    lookup=_registry_latest,
) -> dict[str, Any]:
    """Compare locked versions with official public registries; performs no installs."""
    if not 1 <= max_checks <= 200:
        raise ValueError("max_checks must be between 1 and 200.")

    unique: dict[tuple[str, str, str], dict[str, str]] = {}
    for item in resolved_dependencies:
        ecosystem = item.get("ecosystem", "")
        name = item.get("name", "").strip()
        version = item.get("resolved_version", "").strip()
        if ecosystem in {"python", "npm"} and name and version:
            unique[(ecosystem, name.lower(), version)] = {
                "ecosystem": ecosystem,
                "name": name,
                "resolved_version": version,
            }

    candidates = sorted(
        unique.values(),
        key=lambda item: (item["ecosystem"], item["name"].lower(), item["resolved_version"]),
    )
    results: list[dict[str, str]] = []
    for item in candidates[:max_checks]:
        result = dict(item)
        try:
            latest, registry = lookup(item["ecosystem"], item["name"])
            result["registry"] = registry
            result["latest_stable_version"] = str(latest)
            try:
                current_version = Version(item["resolved_version"].lstrip("v"))
                latest_version = Version(str(latest).lstrip("v"))
            except InvalidVersion:
                result.update({
                    "status": "UNKNOWN",
                    "note": "Version format could not be compared safely.",
                })
            else:
                result["status"] = (
                    "UPDATE_AVAILABLE" if latest_version > current_version else "CURRENT"
                )
                result["note"] = (
                    "A newer stable version is listed by the public registry."
                    if result["status"] == "UPDATE_AVAILABLE"
                    else "No newer stable version was found by this comparison."
                )
        except (HTTPError, URLError, TimeoutError, OSError, ValueError, json.JSONDecodeError) as exc:
            result.update({
                "status": "UNKNOWN",
                "note": f"Registry lookup unavailable ({type(exc).__name__}).",
            })
        except Exception as exc:
            result.update({
                "status": "UNKNOWN",
                "note": f"Registry lookup failed safely ({type(exc).__name__}).",
            })
        results.append(result)

    checked = len(results)
    update_count = sum(item["status"] == "UPDATE_AVAILABLE" for item in results)
    unknown_count = sum(item["status"] == "UNKNOWN" for item in results)
    return {
        "mode": "public-registry-version-check",
        "checked": checked,
        "updates_available": update_count,
        "current": checked - update_count - unknown_count,
        "unknown": unknown_count,
        "skipped": max(0, len(candidates) - checked),
        "results": results,
        "limitations": [
            "Checks only the public PyPI and npm registries; private registries are not queried.",
            "Compares locked versions with the latest stable registry version, not the manifest's allowed version range.",
            "A newer version is not a security advisory and is not proof that an update is compatible or safe.",
            "No package is downloaded, installed, imported, or executed.",
            "Registry results reflect the time of this check and may change.",
        ],
    }
