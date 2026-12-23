from __future__ import annotations

import hashlib
import json
from datetime import datetime, timezone
from typing import Any

from .schema import (
    EvidenceItem,
    Finding,
    FindingCategory,
    FindingConfidence,
    FindingSeverity,
    FindingStatus,
    VerificationStatus,
    utc_now_iso,
)


def _stable_id(*parts: str) -> str:
    canonical = "\x1f".join(parts)
    digest = hashlib.sha256(canonical.encode("utf-8")).hexdigest()[:24]
    return f"fp-{digest}"


def _now_iso(now: datetime | None = None) -> str:
    if now is None:
        return utc_now_iso()
    if now.tzinfo is None:
        now = now.replace(tzinfo=timezone.utc)
    return now.isoformat()


def _evidence(type_: str, source: str = "", detail: str = "", line: int | None = None, **data: Any) -> EvidenceItem:
    payload = {k: v for k, v in data.items() if v is not None}
    return EvidenceItem(type=type_, source=source, detail=detail, line=line, data=payload)


def _finding(
    *,
    category: FindingCategory,
    title: str,
    description: str,
    affected_component: str,
    severity: FindingSeverity,
    confidence: FindingConfidence,
    evidence: list[EvidenceItem],
    source_files: list[str] | None = None,
    explanation: str = "",
    recommended_action: str = "",
    ecosystem: str | None = None,
    installed_version: str | None = None,
    target_version: str | None = None,
    advisory_ids: list[str] | None = None,
    tags: list[str] | None = None,
    id_parts: list[str],
    now: str,
) -> Finding:
    return Finding(
        finding_id=_stable_id(*id_parts),
        category=category,
        title=title,
        description=description,
        affected_component=affected_component,
        ecosystem=ecosystem,
        installed_version=installed_version,
        target_version=target_version,
        severity=severity,
        confidence=confidence,
        evidence=evidence,
        source_files=sorted(set(source_files or [])),
        explanation=explanation,
        recommended_action=recommended_action,
        verification_status=VerificationStatus.NOT_RUN,
        first_detected_at=now,
        last_detected_at=now,
        status=FindingStatus.OPEN,
        advisory_ids=advisory_ids or [],
        tags=tags or [],
    )


def build_findings(
    inventory: dict[str, Any],
    *,
    dependency_updates: dict[str, Any] | None = None,
    advisories: list[dict[str, Any]] | None = None,
    now: datetime | None = None,
) -> dict[str, Any]:
    """Generate deterministic maintenance findings from scanner inventory.

    Inputs are treated as untrusted data; this function does not execute
    repository code or install packages.
    """
    timestamp = _now_iso(now)
    findings: list[Finding] = []

    findings.extend(_findings_from_incomplete(inventory, timestamp))
    findings.extend(_findings_from_unsupported(inventory, timestamp))
    findings.extend(_findings_from_lockfiles(inventory, timestamp))
    findings.extend(_findings_from_constraints(inventory, timestamp))
    findings.extend(_findings_from_unparseable_constraints(inventory, timestamp))
    findings.extend(_findings_from_outdated(inventory, dependency_updates, timestamp))
    findings.extend(_findings_from_advisories(advisories or [], timestamp))
    findings.extend(_findings_from_test_config(inventory, timestamp))
    findings.extend(_findings_from_ci(inventory, timestamp))
    findings.extend(_findings_from_runtime(inventory, timestamp))

    # Deduplicate by finding_id, preserving first but merging evidence/source files.
    deduped: dict[str, Finding] = {}
    for f in findings:
        if f.finding_id not in deduped:
            deduped[f.finding_id] = f
        else:
            existing = deduped[f.finding_id]
            seen = {(e.type, e.source, e.detail, e.line) for e in existing.evidence}
            for e in f.evidence:
                key = (e.type, e.source, e.detail, e.line)
                if key not in seen:
                    existing.evidence.append(e)
                    seen.add(key)
            existing.source_files = sorted(set(existing.source_files + f.source_files))
            existing.advisory_ids = sorted(set(existing.advisory_ids + f.advisory_ids))
            existing.tags = sorted(set(existing.tags + f.tags))

    ordered = sorted(
        deduped.values(),
        key=lambda f: (
            _severity_rank(f.severity),
            f.category.value,
            f.affected_component.lower(),
            f.finding_id,
        ),
    )

    summary = _summarize(ordered)
    return {
        "schema_version": "1.0",
        "generated_at": timestamp,
        "finding_count": len(ordered),
        "summary": summary,
        "findings": [f.model_dump(mode="json") for f in ordered],
    }


def _severity_rank(severity: FindingSeverity) -> int:
    return {
        FindingSeverity.CRITICAL: 0,
        FindingSeverity.HIGH: 1,
        FindingSeverity.MEDIUM: 2,
        FindingSeverity.LOW: 3,
        FindingSeverity.INFO: 4,
    }[severity]


def _summarize(findings: list[Finding]) -> dict[str, Any]:
    by_severity = {s.value: 0 for s in FindingSeverity}
    by_status = {s.value: 0 for s in FindingStatus}
    by_category: dict[str, int] = {}
    for f in findings:
        by_severity[f.severity.value] += 1
        by_status[f.status.value] += 1
        by_category[f.category.value] = by_category.get(f.category.value, 0) + 1
    return {
        "by_severity": by_severity,
        "by_status": by_status,
        "by_category": by_category,
    }


def _findings_from_incomplete(inventory: dict[str, Any], now: str) -> list[Finding]:
    findings: list[Finding] = []
    for item in inventory.get("incomplete", []) or []:
        source = str(item.get("source", "unknown"))
        reason = str(item.get("reason", "Incomplete dependency information"))
        lower_reason = reason.lower()
        is_malformed = "parse error" in lower_reason or "malformed" in lower_reason or "could not be read" in lower_reason
        is_lockfile = source.endswith((".lock", "lock.json", "lock.yaml", "Pipfile.lock"))
        if is_malformed and is_lockfile:
            category = FindingCategory.MALFORMED_LOCKFILE
            severity = FindingSeverity.MEDIUM
            title = f"Malformed lockfile: {source}"
            rec = "Repair or regenerate the lockfile using the project's package manager, then rescan."
        elif is_malformed:
            category = FindingCategory.MALFORMED_CONFIG
            severity = FindingSeverity.MEDIUM
            title = f"Malformed or unreadable manifest/config: {source}"
            rec = "Fix the file format or permissions so PatchPilot can safely interpret it."
        else:
            category = FindingCategory.INCOMPLETE_INVENTORY
            severity = FindingSeverity.LOW
            title = f"Incomplete dependency information: {source}"
            rec = "Review the source and provide supported manifest/lockfile metadata for complete analysis."

        findings.append(_finding(
            category=category,
            title=title,
            description=reason,
            affected_component=source,
            severity=severity,
            confidence=FindingConfidence.HIGH,
            evidence=[_evidence("scan", source=source, detail=reason)],
            source_files=[source] if source != "unknown" else [],
            explanation="Detected during read-only repository inventory scan.",
            recommended_action=rec,
            id_parts=["incomplete", category.value, source, reason],
            now=now,
            tags=["inventory"],
        ))
    return findings


def _findings_from_unsupported(inventory: dict[str, Any], now: str) -> list[Finding]:
    findings: list[Finding] = []
    for item in inventory.get("unsupported_manifests", []) or []:
        source = str(item.get("source", "unknown"))
        reason = str(item.get("reason", "Unsupported manifest"))
        findings.append(_finding(
            category=FindingCategory.UNSUPPORTED_MANIFEST,
            title=f"Unsupported manifest: {source}",
            description=reason,
            affected_component=source,
            severity=FindingSeverity.INFO,
            confidence=FindingConfidence.HIGH,
            evidence=[_evidence("scan", source=source, detail=reason)],
            source_files=[source] if source != "unknown" else [],
            explanation="The scanner detected a manifest it cannot parse in this version.",
            recommended_action="Track support for this ecosystem/manifest or provide an equivalent supported manifest.",
            id_parts=["unsupported", source, reason],
            now=now,
            tags=["inventory"],
        ))
    return findings


def _findings_from_lockfiles(inventory: dict[str, Any], now: str) -> list[Finding]:
    findings: list[Finding] = []
    manifests = set(inventory.get("manifests", []) or [])
    lockfiles = set(inventory.get("lockfiles", []) or [])
    has_python_manifest = any(m.endswith(("pyproject.toml", "setup.cfg", "setup.py", "Pipfile")) or "requirements" in m.lower() for m in manifests)
    has_node_manifest = any(m.endswith("package.json") for m in manifests)
    has_python_lock = any(lf in {"uv.lock", "poetry.lock", "Pipfile.lock", "pdm.lock"} or lf.endswith(".lock") for lf in lockfiles if "package-lock" not in lf and "npm-shrinkwrap" not in lf and "yarn.lock" not in lf and "pnpm-lock" not in lf)
    # Python lockfile detection is heuristic: uv/poetry/pipfile are clear. requirements.txt projects may not require lockfile.
    has_strong_python_lock_expectation = any(m.endswith(("Pipfile", "pyproject.toml")) for m in manifests)
    has_node_lock = any(lf.endswith(("package-lock.json", "npm-shrinkwrap.json", "yarn.lock", "pnpm-lock.yaml")) for lf in lockfiles)

    if has_node_manifest and not has_node_lock:
        findings.append(_finding(
            category=FindingCategory.MISSING_LOCKFILE,
            title="Missing Node.js lockfile",
            description="A package.json manifest was found, but no supported Node.js lockfile was detected.",
            affected_component="package.json",
            ecosystem="npm",
            severity=FindingSeverity.MEDIUM,
            confidence=FindingConfidence.HIGH,
            evidence=[_evidence("manifest", source="package.json", detail="Node manifest present without supported lockfile")],
            source_files=sorted([m for m in manifests if m.endswith("package.json")]),
            explanation="Lockfiles improve reproducibility and enable precise vulnerability/update analysis.",
            recommended_action="Commit an appropriate lockfile (package-lock.json, npm-shrinkwrap.json, yarn.lock, or pnpm-lock.yaml) for the project's package manager.",
            id_parts=["missing-lockfile", "npm"],
            now=now,
            tags=["reproducibility"],
        ))

    if has_strong_python_lock_expectation and not has_python_lock:
        py_sources = sorted([m for m in manifests if m.endswith(("Pipfile", "pyproject.toml"))])
        findings.append(_finding(
            category=FindingCategory.MISSING_LOCKFILE,
            title="Missing Python lockfile",
            description="A Python project manifest was found, but no supported Python lockfile was detected.",
            affected_component=py_sources[0] if py_sources else "pyproject.toml",
            ecosystem="python",
            severity=FindingSeverity.LOW,
            confidence=FindingConfidence.MEDIUM,
            evidence=[_evidence("manifest", source=py_sources[0] if py_sources else "", detail="Python manifest present without supported lockfile")],
            source_files=py_sources,
            explanation="Some Python workflows use lockfiles for reproducibility; absence may be intentional for libraries.",
            recommended_action="If this project expects reproducible installs, add and commit a supported lockfile (uv.lock, poetry.lock, Pipfile.lock, or pdm.lock).",
            id_parts=["missing-lockfile", "python"],
            now=now,
            tags=["reproducibility"],
        ))

    if inventory.get("truncated"):
        findings.append(_finding(
            category=FindingCategory.INCOMPLETE_INVENTORY,
            title="Repository inventory truncated",
            description="The scan hit file-count limits; inventory and findings may be incomplete.",
            affected_component="repository",
            severity=FindingSeverity.MEDIUM,
            confidence=FindingConfidence.HIGH,
            evidence=[_evidence("scan", source="repository", detail="Scan truncated", files_inspected=inventory.get("files_inspected"))],
            explanation="Bounded scans protect resources but can miss manifests, lockfiles, or dependencies.",
            recommended_action="Rescan with appropriate limits or exclude generated/vendor directories not already ignored.",
            id_parts=["incomplete-inventory", "truncated"],
            now=now,
            tags=["inventory"],
        ))
    return findings


def _findings_from_constraints(inventory: dict[str, Any], now: str) -> list[Finding]:
    findings: list[Finding] = []
    for dep in inventory.get("resolved_dependencies", []) or []:
        if dep.get("constraint_assessment") != "OUTSIDE_DECLARED_RANGE":
            continue
        name = str(dep.get("name", "unknown"))
        ecosystem = str(dep.get("ecosystem", "unknown"))
        resolved = str(dep.get("resolved_version", ""))
        lockfile = str(dep.get("lockfile", ""))
        evidence_items = [_evidence("lockfile", source=lockfile, detail=f"Resolved version {resolved} is outside declared manifest range", resolved_version=resolved)]
        source_files = [lockfile] if lockfile else []
        declared = []
        for ev in dep.get("manifest_evidence", []) or []:
            src = str(ev.get("source", ""))
            decl = str(ev.get("declared_version", ""))
            declared.append(f"{src}: {decl}")
            evidence_items.append(_evidence("manifest", source=src, detail=f"Declared version: {decl}", declared_version=decl))
            if src:
                source_files.append(src.split(" [")[0])
        findings.append(_finding(
            category=FindingCategory.INVALID_CONSTRAINT,
            title=f"Resolved dependency outside declared range: {name}",
            description=f"{ecosystem} package {name} resolves to {resolved}, which is outside the declared manifest constraint.",
            affected_component=name,
            ecosystem=ecosystem,
            installed_version=resolved,
            severity=FindingSeverity.MEDIUM,
            confidence=FindingConfidence.HIGH,
            evidence=evidence_items,
            source_files=source_files,
            explanation="The lockfile resolution and manifest declaration disagree based on deterministic PEP 440 evaluation.",
            recommended_action="Update the manifest constraint or regenerate the lockfile so declared and resolved versions agree.",
            id_parts=["invalid-constraint", ecosystem, name.lower(), lockfile],
            now=now,
            tags=["dependency"],
        ))
    return findings


def _findings_from_outdated(inventory: dict[str, Any], dependency_updates: dict[str, Any] | None, now: str) -> list[Finding]:
    findings: list[Finding] = []
    if not dependency_updates:
        return findings
    for item in dependency_updates.get("results", []) or []:
        if item.get("status") != "UPDATE_AVAILABLE":
            continue
        name = str(item.get("name", "unknown"))
        ecosystem = str(item.get("ecosystem", "unknown"))
        current = str(item.get("resolved_version", ""))
        latest = str(item.get("latest_stable_version", ""))
        registry = str(item.get("registry", "public registry"))
        # Find manifest sources for evidence
        source_files = []
        for dep in inventory.get("dependencies", []) or []:
            if str(dep.get("ecosystem")) == ecosystem and str(dep.get("name", "")).lower() == name.lower():
                src = str(dep.get("source", "")).split(" [")[0]
                if src:
                    source_files.append(src)
        findings.append(_finding(
            category=FindingCategory.OUTDATED_DEPENDENCY,
            title=f"Outdated dependency: {name}",
            description=f"{ecosystem} package {name} has a newer stable version available ({current} -> {latest}).",
            affected_component=name,
            ecosystem=ecosystem,
            installed_version=current,
            target_version=latest,
            severity=FindingSeverity.LOW,
            confidence=FindingConfidence.HIGH,
            evidence=[
                _evidence("registry", source=registry, detail=f"Latest stable version reported as {latest}", current=current, latest=latest),
                _evidence("lockfile", source="inventory", detail=f"Resolved version observed as {current}", resolved_version=current),
            ],
            source_files=source_files,
            explanation="Deterministic registry comparison found a newer stable version. This is not a vulnerability finding and compatibility is not guaranteed.",
            recommended_action=f"Review release notes and compatibility, then update {name} in a controlled change with verification.",
            id_parts=["outdated", ecosystem, name.lower()],
            now=now,
            tags=["dependency", "maintenance"],
        ))
    return findings


def _findings_from_unparseable_constraints(inventory: dict[str, Any], now: str) -> list[Finding]:
    """Flag manifest constraints that cannot be parsed (deterministic, offline).

    Conservative: only plain Python specifier strings are checked; URLs, VCS
    refs, extras and markers are left to Requirement's own grammar.
    """
    from packaging.requirements import InvalidRequirement, Requirement

    findings: list[Finding] = []
    for dep in inventory.get("dependencies", []) or []:
        if str(dep.get("ecosystem")) != "python":
            continue
        name = str(dep.get("name") or "").strip()
        declared = str(dep.get("declared_version") or "").strip()
        if not name or not declared:
            continue
        if any(tok in declared for tok in ("://", "git+", "file:", "@")):
            continue
        try:
            Requirement(f"{name}{declared}")
        except InvalidRequirement:
            source = str(dep.get("source") or "").split(" [")[0]
            findings.append(_finding(
                category=FindingCategory.INVALID_CONSTRAINT,
                title=f"Unparseable dependency constraint: {name}",
                description=f"The declared constraint '{declared}' for {name} cannot be parsed; dependency resolution and update checks are unreliable until it is corrected.",
                affected_component=name,
                ecosystem="python",
                severity=FindingSeverity.MEDIUM,
                confidence=FindingConfidence.HIGH,
                evidence=[_evidence("manifest", source=source, detail=f"Declared constraint could not be parsed: {declared}", declared_version=declared)],
                source_files=[source] if source else [],
                explanation="Deterministic PEP 440/Requirement parsing rejected this constraint. No version was inferred.",
                recommended_action=f"Correct the {name} constraint to a valid PEP 440 specifier, then rescan.",
                id_parts=["invalid-constraint", name.lower(), declared, source],
                now=now,
                tags=["dependency", "manifest"],
            ))
    return findings


def _findings_from_advisories(advisories: list[dict[str, Any]], now: str) -> list[Finding]:
    findings: list[Finding] = []
    for adv in advisories:
        if adv.get("status") != "VULNERABLE":
            continue
        adv_id = str(adv.get("advisory_id") or adv.get("id") or "unknown")
        pkg = str(adv.get("package") or adv.get("name") or "unknown")
        ecosystem = str(adv.get("ecosystem", "unknown"))
        installed = str(adv.get("installed_version", ""))
        fixed = adv.get("fixed_version")
        severity_raw = str(adv.get("severity", "HIGH")).upper()
        severity = FindingSeverity[severity_raw] if severity_raw in FindingSeverity.__members__ else FindingSeverity.HIGH
        source = str(adv.get("source", "advisory"))
        url = str(adv.get("url", ""))
        findings.append(_finding(
            category=FindingCategory.SECURITY_ADVISORY,
            title=f"Security advisory: {pkg} ({adv_id})",
            description=str(adv.get("summary") or adv.get("description") or f"Advisory {adv_id} affects {pkg}."),
            affected_component=pkg,
            ecosystem=ecosystem,
            installed_version=installed or None,
            target_version=str(fixed) if fixed else None,
            severity=severity,
            confidence=FindingConfidence.HIGH,
            evidence=[
                _evidence("advisory", source=source, detail=f"Advisory {adv_id} matched installed version {installed}", advisory_id=adv_id, url=url, fixed_version=fixed),
            ],
            source_files=[],
            explanation="Matched by deterministic advisory version-range evaluation.",
            recommended_action=f"Upgrade {pkg} to a fixed version ({fixed})" + " and verify." if fixed else f"Review advisory {adv_id} and apply vendor-recommended remediation.",
            advisory_ids=[adv_id],
            id_parts=["advisory", ecosystem, pkg.lower(), adv_id],
            now=now,
            tags=["security"],
        ))
    return findings


def _findings_from_test_config(inventory: dict[str, Any], now: str) -> list[Finding]:
    findings: list[Finding] = []
    manifests = set(inventory.get("manifests", []) or [])
    test_configs = inventory.get("test_configuration", []) or []
    has_python = any(m.endswith((".py", "pyproject.toml", "setup.cfg", "setup.py")) or "requirements" in m.lower() for m in manifests) or "Python" in (inventory.get("languages") or [])
    has_node = any(m.endswith("package.json") for m in manifests) or "JavaScript" in (inventory.get("languages") or []) or "TypeScript" in (inventory.get("languages") or [])

    # Only report missing test config when there is clear project signal (manifest exists)
    if has_python and not any("pytest" in str(c).lower() or "tox" in str(c).lower() or "unittest" in str(c).lower() or "pyproject" in str(c).lower() for c in test_configs) and any(m.endswith("pyproject.toml") or "requirements" in m for m in manifests):
        py_manifest = next((m for m in manifests if m.endswith("pyproject.toml") or "requirements" in m), "python project")
        findings.append(_finding(
            category=FindingCategory.BROKEN_TEST_CONFIG,
            title="No Python test configuration detected",
            description="Python project signals were found, but no supported test configuration was detected by the scanner.",
            affected_component=py_manifest,
            ecosystem="python",
            severity=FindingSeverity.LOW,
            confidence=FindingConfidence.LOW,
            evidence=[_evidence("scan", source=py_manifest, detail="No pytest/tox/unittest config detected in supported locations")],
            source_files=[py_manifest] if py_manifest != "python project" else [],
            explanation="Absence of detectable test config may indicate missing tests or unsupported test tooling.",
            recommended_action="Add a supported test configuration (e.g., pytest in pyproject.toml/pytest.ini) or document the project's test command.",
            id_parts=["missing-test-config", "python"],
            now=now,
            tags=["testing"],
        ))

    if has_node and any(m.endswith("package.json") for m in manifests):
        pkg_files = [m for m in manifests if m.endswith("package.json")]
        has_test_script = any("npm test" in str(c) for c in test_configs)
        if not has_test_script:
            findings.append(_finding(
                category=FindingCategory.BROKEN_TEST_CONFIG,
                title="No Node.js test script detected",
                description="A package.json was found, but no test script was detected by the scanner.",
                affected_component=pkg_files[0],
                ecosystem="npm",
                severity=FindingSeverity.LOW,
                confidence=FindingConfidence.LOW,
                evidence=[_evidence("manifest", source=pkg_files[0], detail="No scripts.test detected in package.json")],
                source_files=pkg_files,
                explanation="Absence of a test script may be intentional; the scanner reports it as low-confidence maintenance risk.",
                recommended_action="Add a `test` script in package.json or document how tests are run.",
                id_parts=["missing-test-config", "npm"],
                now=now,
                tags=["testing"],
            ))
    return findings


def _findings_from_ci(inventory: dict[str, Any], now: str) -> list[Finding]:
    findings: list[Finding] = []
    workflows = inventory.get("ci_workflows", []) or []
    manifests = inventory.get("manifests", []) or []
    if manifests and not workflows:
        # Only low-confidence/info when project looks like it may want CI; don't overclaim
        findings.append(_finding(
            category=FindingCategory.CI_CONFIG_ISSUE,
            title="No GitHub Actions workflows detected",
            description="The repository contains project manifests but no GitHub Actions workflow files were detected under .github/workflows.",
            affected_component=".github/workflows",
            severity=FindingSeverity.INFO,
            confidence=FindingConfidence.LOW,
            evidence=[_evidence("scan", source=".github/workflows", detail="No .yml/.yaml workflow files detected")],
            explanation="CI may be provided by another system; this is a low-confidence observation.",
            recommended_action="If CI is expected, add a workflow; if using another CI system, this finding can be dismissed.",
            id_parts=["missing-ci", "github-actions"],
            now=now,
            tags=["ci"],
        ))
    return findings


def _findings_from_runtime(inventory: dict[str, Any], now: str) -> list[Finding]:
    """Detect unsupported/declared runtime issues from inventory evidence.

    This is conservative: only emits findings when explicit runtime declarations
    are present and clearly problematic/unsupported by policy.
    """
    findings: list[Finding] = []
    # Check for python version declarations in dependency source hints if present
    for dep in inventory.get("dependencies", []) or []:
        src = str(dep.get("source", ""))
        name = str(dep.get("name", ""))
        version = str(dep.get("declared_version", ""))
        if name.lower() == "python" and src.endswith("pyproject.toml [poetry.dependencies]"):
            # Poetry python constraint - flag very old constraints as maintenance risk
            if any(old in version for old in ["^2", "~2", "2.7", "3.6", "3.7"]):
                findings.append(_finding(
                    category=FindingCategory.UNSUPPORTED_RUNTIME,
                    title="Potentially unsupported Python runtime constraint",
                    description=f"Declared Python constraint `{version}` may target an unsupported runtime.",
                    affected_component="python",
                    ecosystem="python",
                    installed_version=version,
                    severity=FindingSeverity.MEDIUM,
                    confidence=FindingConfidence.MEDIUM,
                    evidence=[_evidence("manifest", source=src.split(" [")[0], detail=f"Python constraint: {version}")],
                    source_files=[src.split(" [")[0]],
                    explanation="Based on declared constraint only; actual runtime may differ.",
                    recommended_action="Review supported Python versions and update the declared constraint and CI/runtime accordingly.",
                    id_parts=["runtime", "python", version],
                    now=now,
                    tags=["runtime"],
                ))
    return findings