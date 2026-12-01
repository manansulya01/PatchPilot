from __future__ import annotations

import re
from typing import Any

from packaging.specifiers import InvalidSpecifier, SpecifierSet


def _python_name(name: str) -> str:
    """Apply PEP 503 normalization for Python distribution names."""
    name_without_extras = re.sub(r"\\[.*\\]$", "", name.strip())
    return re.sub(r"[-_.]+", "-", name_without_extras).lower()


def _npm_name(name: str) -> str:
    return name.strip().lower()


def annotate_dependency_scope(
    resolved_dependencies: list[dict[str, str]],
    declared_dependencies: list[dict[str, str]],
    *,
    inventory_truncated: bool = False,
) -> list[dict[str, Any]]:
    """Attach manifest evidence without inferring transitivity from absence.

    A lockfile package is DIRECT only when a scanned manifest declares it.
    Absence from scanned manifests is not proof of transitivity: workspaces,
    unsupported manifests, aliases, and dynamic declarations can be missed.
    """
    declarations: dict[tuple[str, str], list[dict[str, str]]] = {}
    for item in declared_dependencies:
        ecosystem = item.get("ecosystem", "")
        name = item.get("name", "").strip()
        if ecosystem not in {"python", "npm"} or not name:
            continue
        normalize = _python_name if ecosystem == "python" else _npm_name
        key = (ecosystem, normalize(name))
        declarations.setdefault(key, []).append(item)

    annotated: list[dict[str, Any]] = []
    for dependency in resolved_dependencies:
        item: dict[str, Any] = dict(dependency)
        ecosystem = item.get("ecosystem", "")
        name = item.get("name", "")
        normalize = _python_name if ecosystem == "python" else _npm_name
        matches = declarations.get((ecosystem, normalize(name)), [])
        if matches:
            item["scope"] = "DIRECT"
            item["manifest_evidence"] = [
                {"source": match.get("source", ""), "declared_version": match.get("declared_version", "unspecified")}
                for match in matches
            ]
            if ecosystem == "python":
                assessments = []
                for match in matches:
                    raw = match.get("declared_version", "").strip()
                    try:
                        specifier = SpecifierSet(raw)
                        allowed = specifier.contains(item.get("resolved_version", ""), prereleases=True)
                    except (InvalidSpecifier, ValueError):
                        assessments.append("UNKNOWN")
                    else:
                        assessments.append("ALLOWED" if allowed else "OUTSIDE_DECLARED_RANGE")
                item["constraint_assessment"] = (
                    "ALLOWED" if "ALLOWED" in assessments
                    else "UNKNOWN" if "UNKNOWN" in assessments
                    else "OUTSIDE_DECLARED_RANGE"
                )
            else:
                # npm ranges include aliases, tags, workspace and semver syntax;
                # do not claim compatibility without a dedicated semver parser.
                item["constraint_assessment"] = "UNKNOWN"
                item["constraint_note"] = "npm manifest range was recorded but not evaluated."
        else:
            item["scope"] = "UNKNOWN" if inventory_truncated else "NOT_DECLARED_IN_SCANNED_MANIFESTS"
            item["manifest_evidence"] = []
            item["constraint_assessment"] = "UNKNOWN"
            item["constraint_note"] = (
                "Inventory was truncated; direct-dependency classification is incomplete."
                if inventory_truncated
                else "No matching declaration was found in supported scanned manifests; this does not prove the package is transitive."
            )
        annotated.append(item)
    return annotated
