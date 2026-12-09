"""Versioned findings schema for PatchPilot.

Schema version 1.0 - deterministic, evidence-backed maintenance findings.
Deterministic facts (IDs, severity, confidence, evidence, status transitions
from scans) are produced by the engine; AI explanations may be attached later
but must not override deterministic evidence.
"""

from __future__ import annotations

from datetime import datetime, timezone
from enum import Enum
from typing import Any, Literal

from pydantic import BaseModel, Field


SCHEMA_VERSION = "1.0"


class FindingCategory(str, Enum):
    OUTDATED_DEPENDENCY = "OUTDATED_DEPENDENCY"
    INVALID_CONSTRAINT = "INVALID_CONSTRAINT"
    MISSING_LOCKFILE = "MISSING_LOCKFILE"
    MALFORMED_LOCKFILE = "MALFORMED_LOCKFILE"
    UNSUPPORTED_RUNTIME = "UNSUPPORTED_RUNTIME"
    MISSING_CONFIG = "MISSING_CONFIG"
    MALFORMED_CONFIG = "MALFORMED_CONFIG"
    BROKEN_TEST_CONFIG = "BROKEN_TEST_CONFIG"
    CI_CONFIG_ISSUE = "CI_CONFIG_ISSUE"
    UNSUPPORTED_MANIFEST = "UNSUPPORTED_MANIFEST"
    INCOMPLETE_INVENTORY = "INCOMPLETE_INVENTORY"
    SECURITY_ADVISORY = "SECURITY_ADVISORY"
    MAINTENANCE_RISK = "MAINTENANCE_RISK"


class FindingSeverity(str, Enum):
    CRITICAL = "CRITICAL"
    HIGH = "HIGH"
    MEDIUM = "MEDIUM"
    LOW = "LOW"
    INFO = "INFO"


class FindingConfidence(str, Enum):
    HIGH = "HIGH"
    MEDIUM = "MEDIUM"
    LOW = "LOW"


class FindingStatus(str, Enum):
    OPEN = "OPEN"
    RESOLVED = "RESOLVED"
    DISMISSED = "DISMISSED"


class VerificationStatus(str, Enum):
    NOT_RUN = "NOT_RUN"
    RUNNING = "RUNNING"
    PASSED = "PASSED"
    FAILED = "FAILED"
    TIMED_OUT = "TIMED_OUT"
    BLOCKED = "BLOCKED"
    UNKNOWN = "UNKNOWN"


class EvidenceItem(BaseModel):
    type: str = Field(..., description="Evidence kind, e.g. manifest, lockfile, registry, advisory, scan")
    source: str = Field(default="", description="File path, URL, or source identifier")
    detail: str = Field(default="", description="Human-readable factual detail")
    line: int | None = Field(default=None, description="1-based line number when known")
    data: dict[str, Any] = Field(default_factory=dict, description="Structured evidence payload")


class Finding(BaseModel):
    schema_version: str = Field(default=SCHEMA_VERSION)
    finding_id: str = Field(..., description="Stable deterministic ID across repeated scans")
    category: FindingCategory
    title: str
    description: str
    affected_component: str = Field(default="", description="Package, component, or file affected")
    ecosystem: str | None = Field(default=None)
    installed_version: str | None = Field(default=None)
    target_version: str | None = Field(default=None)
    severity: FindingSeverity
    confidence: FindingConfidence
    evidence: list[EvidenceItem] = Field(default_factory=list)
    source_files: list[str] = Field(default_factory=list)
    explanation: str = Field(default="", description="Deterministic/AI explanation; AI must not override evidence")
    recommended_action: str = Field(default="")
    verification_status: VerificationStatus = Field(default=VerificationStatus.NOT_RUN)
    first_detected_at: str
    last_detected_at: str
    status: FindingStatus = Field(default=FindingStatus.OPEN)
    advisory_ids: list[str] = Field(default_factory=list)
    tags: list[str] = Field(default_factory=list)


def utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()