from __future__ import annotations

import re
from typing import Any

from packaging.specifiers import InvalidSpecifier, SpecifierSet


def _python_name(name: str) -> str:
    """Apply PEP 503 normalization for Python distribution names."""
    name_without_extras = re.sub(r"\[.*\]$", "", name.strip())
    return re.sub(r"[-_.]+", "-", name_without_extras).lower()


def _npm_name(name: str) -> str:
    return name.strip().lower()


def _normalize(ecosystem: str, name: str) -> str:
    if ecosystem == "python":
        return _python_name(name)
    if ecosystem == "npm":
        return _npm_name(name)
    return name.strip().lower()


def annotate_dependency_scope(
    resolved_dependencies: list[dict[str, str]],
    declared_dependencies: list[dict[str, str]],
    *,
    inventory_truncated: bool = False,
) -> list[dict[str, Any]]:
    """Attach manifest evidence without inferring transitivity from absence.

    Scope values:
    - DIRECT: declared in a supported scanned manifest, or lockfile provides direct evidence.
    - TRANSITIVE: lockfile evidence indicates it is not direct and is required through dependency graph; only when evidence supports it.
    - UNKNOWN: insufficient evidence to classify safely.
    """
    declarations: dict[tuple[str, str], list[dict[str, str]]] = {}
    for item in declared_dependencies:
        ecosystem = item.get("ecosystem", "")
        name = item.get("name", "").strip()
        if not ecosystem or not name:
            continue
        key = (ecosystem, _normalize(ecosystem, name))
        declarations.setdefault(key, []).append(item)

    annotated: list[dict[str, Any]] = []
    for dependency in resolved_dependencies:
        item: dict[str, Any] = dict(dependency)
        ecosystem = item.get("ecosystem", "")
        name = item.get("name", "")
        key = (ecosystem, _normalize(ecosystem, name))
        matches = declarations.get(key, [])

        lockfile_direct = item.get("lockfile_direct") == "true"
        lockfile_kind = item.get("dependency_kind", "")

        if matches or lockfile_direct:
            item["scope"] = "DIRECT"
            item["scope_evidence"] = []
            if matches:
                item["scope_evidence"].append({"type": "manifest", "detail": "Declared in scanned manifest"})
            if lockfile_direct:
                item["scope_evidence"].append({"type": "lockfile", "detail": "Lockfile marks package as direct/root dependency"})
            item["manifest_evidence"] = [
                {
                    "source": match.get("source", ""),
                    "declared_version": match.get("declared_version", "unspecified"),
                }
                for match in matches
            ]
            if ecosystem == "python" and matches:
                assessments = []
                for match in matches:
                    raw = str(match.get("declared_version", "")).strip()
                    # Strip environment marker for specifier evaluation
                    spec_part = raw.split(";", 1)[0].strip()
                    if spec_part in {"", "unspecified", "*"}:
                        assessments.append("UNKNOWN")
                        continue
                    if spec_part.startswith("{"):
                        assessments.append("UNKNOWN")
                        continue
                    try:
                        specifier = SpecifierSet(spec_part)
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
            elif ecosystem == "python":
                item["constraint_assessment"] = "UNKNOWN"
                item["constraint_note"] = "Package marked direct by lockfile evidence; no supported manifest declaration was matched for constraint evaluation."
            else:
                item["constraint_assessment"] = "UNKNOWN"
                item["constraint_note"] = "npm manifest range was recorded but not evaluated by this scanner."
        else:
            # No manifest match, no lockfile-direct evidence.
            transitive_evidence = dependency.get("lockfile_transitive_evidence")
            if inventory_truncated:
                item["scope"] = "UNKNOWN"
                item["scope_evidence"] = []
                item["manifest_evidence"] = []
                item["constraint_assessment"] = "UNKNOWN"
                item["constraint_note"] = "Inventory was truncated; dependency classification is incomplete."
            elif transitive_evidence:
                item["scope"] = "TRANSITIVE"
                item["scope_evidence"] = [{"type": "lockfile", "detail": str(transitive_evidence)}]
                item["manifest_evidence"] = []
                item["constraint_assessment"] = "UNKNOWN"
                item["constraint_note"] = "Classified as transitive based on lockfile evidence; no scanned manifest declares this package directly."
            else:
                item["scope"] = "UNKNOWN"
                item["scope_evidence"] = []
                item["manifest_evidence"] = []
                item["constraint_assessment"] = "UNKNOWN"
                item["constraint_note"] = (
                    "No matching declaration was found in supported scanned manifests and no lockfile evidence proved transitivity; scope is unknown."
                )

        # Keep backward-compatible field names/values where possible? Existing tests expect scope values.
        # We now use UNKNOWN instead of NOT_DECLARED_IN_SCANNED_MANIFESTS for unmatched without evidence.
        annotated.append(item)
    return annotated