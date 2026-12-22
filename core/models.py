from __future__ import annotations

from datetime import datetime, timezone

from sqlalchemy import Boolean, DateTime, ForeignKey, Index, Integer, String, Text, UniqueConstraint
from sqlalchemy import JSON
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


class Base(DeclarativeBase):
    pass


class User(Base):
    __tablename__ = "users"

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    email: Mapped[str] = mapped_column(String(320), unique=True, index=True)
    password_hash: Mapped[str] = mapped_column(String(255))
    role: Mapped[str] = mapped_column(String(32), default="user")  # user|admin
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, onupdate=utcnow)

    repositories = relationship("Repository", back_populates="owner", cascade="all, delete-orphan")
    sessions = relationship("AuthSession", back_populates="user", cascade="all, delete-orphan")


class AuthSession(Base):
    __tablename__ = "auth_sessions"

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    token_hash: Mapped[str] = mapped_column(String(128), unique=True, index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), index=True)
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    user = relationship("User", back_populates="sessions")


class Repository(Base):
    __tablename__ = "repositories"

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    owner_id: Mapped[str] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    name: Mapped[str] = mapped_column(String(200))
    path: Mapped[str] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, onupdate=utcnow)
    last_scanned_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    last_scan_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    scan_schedule_enabled: Mapped[bool] = mapped_column(Boolean, default=False)
    scan_interval_hours: Mapped[int] = mapped_column(Integer, default=24)
    last_scheduled_scan_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    metadata_json: Mapped[dict] = mapped_column(JSON, default=dict)

    owner = relationship("User", back_populates="repositories")
    scans = relationship("Scan", back_populates="repository", cascade="all, delete-orphan")
    findings = relationship("Finding", back_populates="repository", cascade="all, delete-orphan")


class Scan(Base):
    __tablename__ = "scans"
    __table_args__ = (Index("idx_scans_repo_started", "repository_id", "started_at"), Index("idx_scans_status_started", "status", "started_at"))

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    repository_id: Mapped[str] = mapped_column(ForeignKey("repositories.id", ondelete="CASCADE"), index=True)
    requested_by_user_id: Mapped[str | None] = mapped_column(String(64), nullable=True, index=True)
    status: Mapped[str] = mapped_column(String(32), index=True)  # QUEUED|RUNNING|COMPLETED|FAILED|CANCELLED
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, onupdate=utcnow)
    claimed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    heartbeat_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    worker_id: Mapped[str | None] = mapped_column(String(128), nullable=True)
    attempt_count: Mapped[int] = mapped_column(Integer, default=0)
    max_attempts: Mapped[int] = mapped_column(Integer, default=2)
    files_inspected: Mapped[int] = mapped_column(Integer, default=0)
    truncated: Mapped[bool] = mapped_column(Boolean, default=False)
    params_json: Mapped[dict] = mapped_column(JSON, default=dict)
    inventory_json: Mapped[dict] = mapped_column(JSON, default=dict)
    findings_summary_json: Mapped[dict] = mapped_column(JSON, default=dict)
    error: Mapped[str | None] = mapped_column(Text, nullable=True)

    repository = relationship("Repository", back_populates="scans")


class Finding(Base):
    __tablename__ = "findings"
    __table_args__ = (
        UniqueConstraint("repository_id", "finding_key", name="uq_finding_repo_key"),
        Index("idx_findings_repo_status", "repository_id", "status"),
        Index("idx_findings_repo_severity", "repository_id", "severity"),
        Index("idx_findings_repo_category", "repository_id", "category"),
    )

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    repository_id: Mapped[str] = mapped_column(ForeignKey("repositories.id", ondelete="CASCADE"), index=True)
    finding_key: Mapped[str] = mapped_column(String(128), index=True)
    category: Mapped[str] = mapped_column(String(64))
    title: Mapped[str] = mapped_column(Text)
    description: Mapped[str] = mapped_column(Text)
    affected_component: Mapped[str] = mapped_column(Text)
    ecosystem: Mapped[str | None] = mapped_column(String(32), nullable=True)
    installed_version: Mapped[str | None] = mapped_column(String(128), nullable=True)
    target_version: Mapped[str | None] = mapped_column(String(128), nullable=True)
    severity: Mapped[str] = mapped_column(String(16))
    confidence: Mapped[str] = mapped_column(String(16))
    evidence_json: Mapped[list] = mapped_column(JSON, default=list)
    source_files_json: Mapped[list] = mapped_column(JSON, default=list)
    explanation: Mapped[str] = mapped_column(Text, default="")
    recommended_action: Mapped[str] = mapped_column(Text, default="")
    verification_status: Mapped[str] = mapped_column(String(32), default="NOT_RUN")
    first_detected_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    last_detected_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    status: Mapped[str] = mapped_column(String(16), default="OPEN")
    advisory_ids_json: Mapped[list] = mapped_column(JSON, default=list)
    tags_json: Mapped[list] = mapped_column(JSON, default=list)
    latest_scan_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    raw_json: Mapped[dict] = mapped_column(JSON, default=dict)

    repository = relationship("Repository", back_populates="findings")


class AuditEvent(Base):
    __tablename__ = "audit_events"
    __table_args__ = (Index("idx_audit_created", "created_at"), Index("idx_audit_actor", "actor_user_id"))

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, index=True)
    actor_user_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    action: Mapped[str] = mapped_column(String(128))
    resource_type: Mapped[str] = mapped_column(String(64))
    resource_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    detail_json: Mapped[dict] = mapped_column(JSON, default=dict)
    ip_address: Mapped[str | None] = mapped_column(String(64), nullable=True)

class GitHubConnection(Base):
    __tablename__ = "github_connections"

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    provider: Mapped[str] = mapped_column(String(32), default="github_app")  # github_app|oauth|pat
    github_user_id: Mapped[str | None] = mapped_column(String(64), nullable=True, index=True)
    github_login: Mapped[str | None] = mapped_column(String(255), nullable=True)
    installation_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    scopes_json: Mapped[list] = mapped_column(JSON, default=list)
    permissions_json: Mapped[dict] = mapped_column(JSON, default=dict)
    access_token_encrypted: Mapped[str | None] = mapped_column(Text, nullable=True)
    refresh_token_encrypted: Mapped[str | None] = mapped_column(Text, nullable=True)
    token_expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    status: Mapped[str] = mapped_column(String(32), default="active")  # active|revoked|error
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, onupdate=utcnow)
    last_validated_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    metadata_json: Mapped[dict] = mapped_column(JSON, default=dict)


class GitHubRepoLink(Base):
    __tablename__ = "github_repo_links"
    __table_args__ = (UniqueConstraint("connection_id", "github_repo_id", name="uq_github_repo_conn"),)

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    connection_id: Mapped[str] = mapped_column(ForeignKey("github_connections.id", ondelete="CASCADE"), index=True)
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    local_repository_id: Mapped[str | None] = mapped_column(ForeignKey("repositories.id", ondelete="SET NULL"), nullable=True, index=True)
    github_repo_id: Mapped[str] = mapped_column(String(64), index=True)
    owner_login: Mapped[str] = mapped_column(String(255))
    name: Mapped[str] = mapped_column(String(255))
    full_name: Mapped[str] = mapped_column(String(512), index=True)
    default_branch: Mapped[str | None] = mapped_column(String(255), nullable=True)
    private: Mapped[bool] = mapped_column(Boolean, default=False)
    archived: Mapped[bool] = mapped_column(Boolean, default=False)
    disabled: Mapped[bool] = mapped_column(Boolean, default=False)
    html_url: Mapped[str | None] = mapped_column(Text, nullable=True)
    clone_url: Mapped[str | None] = mapped_column(Text, nullable=True)
    permissions_json: Mapped[dict] = mapped_column(JSON, default=dict)
    last_synced_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    last_commit_sha: Mapped[str | None] = mapped_column(String(128), nullable=True)
    sync_status: Mapped[str] = mapped_column(String(32), default="idle")  # idle|syncing|ok|error
    sync_error: Mapped[str | None] = mapped_column(Text, nullable=True)
    selected: Mapped[bool] = mapped_column(Boolean, default=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, onupdate=utcnow)
    metadata_json: Mapped[dict] = mapped_column(JSON, default=dict)


class WebhookDelivery(Base):
    __tablename__ = "webhook_deliveries"
    __table_args__ = (UniqueConstraint("source", "delivery_id", name="uq_webhook_source_delivery"),)

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    source: Mapped[str] = mapped_column(String(32), default="github")
    delivery_id: Mapped[str] = mapped_column(String(128), index=True)
    event: Mapped[str] = mapped_column(String(64), index=True)
    signature_valid: Mapped[bool] = mapped_column(Boolean, default=False)
    payload_json: Mapped[dict] = mapped_column(JSON, default=dict)
    received_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    processed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    next_attempt_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True, index=True)
    locked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    status: Mapped[str] = mapped_column(String(32), default="received")  # received|processing|processed|failed_retry|dead_letter|ignored|duplicate
    error: Mapped[str | None] = mapped_column(Text, nullable=True)
    attempt_count: Mapped[int] = mapped_column(Integer, default=0)


class OAuthState(Base):
    __tablename__ = "oauth_states"

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    provider: Mapped[str] = mapped_column(String(32), default="github")
    state: Mapped[str] = mapped_column(String(255), unique=True, index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), index=True)
    used_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    metadata_json: Mapped[dict] = mapped_column(JSON, default=dict)


class Investigation(Base):
    __tablename__ = "investigations"
    __table_args__ = (Index("idx_investigations_repo_finding", "repository_id", "finding_key"),)

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    repository_id: Mapped[str] = mapped_column(ForeignKey("repositories.id", ondelete="CASCADE"), index=True)
    finding_id: Mapped[str | None] = mapped_column(String(64), nullable=True, index=True)
    finding_key: Mapped[str] = mapped_column(String(128), index=True)
    scan_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    created_by_user_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    status: Mapped[str] = mapped_column(String(32), default="COMPLETED")
    schema_version: Mapped[str] = mapped_column(String(16), default="1.0")
    summary: Mapped[str] = mapped_column(Text, default="")
    facts_json: Mapped[list] = mapped_column(JSON, default=list)
    evidence_json: Mapped[list] = mapped_column(JSON, default=list)
    hypotheses_json: Mapped[list] = mapped_column(JSON, default=list)
    recommendations_json: Mapped[list] = mapped_column(JSON, default=list)
    unknowns_json: Mapped[list] = mapped_column(JSON, default=list)
    confidence: Mapped[str] = mapped_column(String(16), default="MEDIUM")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    metadata_json: Mapped[dict] = mapped_column(JSON, default=dict)


class RepairPlan(Base):
    __tablename__ = "repair_plans"
    __table_args__ = (Index("idx_repair_plans_repo_finding", "repository_id", "finding_key"),)

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    repository_id: Mapped[str] = mapped_column(ForeignKey("repositories.id", ondelete="CASCADE"), index=True)
    finding_id: Mapped[str | None] = mapped_column(String(64), nullable=True, index=True)
    finding_key: Mapped[str] = mapped_column(String(128), index=True)
    investigation_id: Mapped[str | None] = mapped_column(String(64), nullable=True, index=True)
    scan_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    created_by_user_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    status: Mapped[str] = mapped_column(String(32), default="DRAFT")
    schema_version: Mapped[str] = mapped_column(String(16), default="1.0")
    strategy: Mapped[str] = mapped_column(String(32), default="manual_review")
    actionable: Mapped[bool] = mapped_column(Boolean, default=False)
    title: Mapped[str] = mapped_column(Text, default="")
    summary: Mapped[str] = mapped_column(Text, default="")
    steps_json: Mapped[list] = mapped_column(JSON, default=list)
    checks_json: Mapped[list] = mapped_column(JSON, default=list)
    risks_json: Mapped[list] = mapped_column(JSON, default=list)
    blockers_json: Mapped[list] = mapped_column(JSON, default=list)
    unknowns_json: Mapped[list] = mapped_column(JSON, default=list)
    evidence_refs_json: Mapped[dict] = mapped_column(JSON, default=dict)
    rollback_plan: Mapped[str] = mapped_column(Text, default="")
    verification_status: Mapped[str] = mapped_column(String(32), default="NOT_RUN")
    confidence: Mapped[str] = mapped_column(String(16), default="MEDIUM")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    metadata_json: Mapped[dict] = mapped_column(JSON, default=dict)


class CandidatePatch(Base):
    __tablename__ = "candidate_patches"
    __table_args__ = (Index("idx_candidate_patches_repo_finding", "repository_id", "finding_key"),)

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    repository_id: Mapped[str] = mapped_column(ForeignKey("repositories.id", ondelete="CASCADE"), index=True)
    repair_plan_id: Mapped[str] = mapped_column(ForeignKey("repair_plans.id", ondelete="CASCADE"), index=True)
    finding_id: Mapped[str | None] = mapped_column(String(64), nullable=True, index=True)
    finding_key: Mapped[str] = mapped_column(String(128), index=True)
    investigation_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    status: Mapped[str] = mapped_column(String(32), default="GENERATED", index=True)
    component: Mapped[str] = mapped_column(String(255), default="")
    installed_version: Mapped[str | None] = mapped_column(String(128), nullable=True)
    target_version: Mapped[str | None] = mapped_column(String(128), nullable=True)
    patch_text: Mapped[str] = mapped_column(Text, default="")
    patch_sha256: Mapped[str] = mapped_column(String(64), default="", index=True)
    changed_files_json: Mapped[list] = mapped_column(JSON, default=list)
    base_commit_sha: Mapped[str | None] = mapped_column(String(128), nullable=True)
    validation_json: Mapped[dict] = mapped_column(JSON, default=dict)
    created_by_user_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    discarded_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    discard_reason: Mapped[str] = mapped_column(Text, default="")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    metadata_json: Mapped[dict] = mapped_column(JSON, default=dict)


class VerificationRun(Base):
    __tablename__ = "verification_runs"
    __table_args__ = (Index("idx_verification_runs_repo_patch", "repository_id", "candidate_patch_id"),)

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    repository_id: Mapped[str] = mapped_column(ForeignKey("repositories.id", ondelete="CASCADE"), index=True)
    candidate_patch_id: Mapped[str] = mapped_column(ForeignKey("candidate_patches.id", ondelete="CASCADE"), index=True)
    repair_plan_id: Mapped[str | None] = mapped_column(String(64), nullable=True, index=True)
    finding_key: Mapped[str] = mapped_column(String(128), index=True)
    check_name: Mapped[str] = mapped_column(String(64), default="pytest")
    mode: Mapped[str] = mapped_column(String(16), default="patched")  # patched|baseline
    status: Mapped[str] = mapped_column(String(32), default="QUEUED", index=True)  # QUEUED|RUNNING|PASSED|FAILED|TIMED_OUT|BLOCKED|ERROR
    runner_kind: Mapped[str] = mapped_column(String(64), default="not_run")
    isolation_level: Mapped[str] = mapped_column(String(64), default="none")
    patch_sha256: Mapped[str] = mapped_column(String(64), default="")
    command_json: Mapped[list] = mapped_column(JSON, default=list)
    exit_code: Mapped[int | None] = mapped_column(Integer, nullable=True)
    timed_out: Mapped[bool] = mapped_column(Boolean, default=False)
    stdout_text: Mapped[str] = mapped_column(Text, default="")
    stderr_text: Mapped[str] = mapped_column(Text, default="")
    stdout_truncated: Mapped[bool] = mapped_column(Boolean, default=False)
    stderr_truncated: Mapped[bool] = mapped_column(Boolean, default=False)
    error_detail: Mapped[str] = mapped_column(Text, default="")
    duration_ms: Mapped[int | None] = mapped_column(Integer, nullable=True)
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    environment_json: Mapped[dict] = mapped_column(JSON, default=dict)
    triggered_by_user_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    worker_id: Mapped[str | None] = mapped_column(String(128), nullable=True, index=True)
    lease_expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True, index=True)
    heartbeat_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    attempt_count: Mapped[int] = mapped_column(Integer, default=0)
    max_attempts: Mapped[int] = mapped_column(Integer, default=3)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    metadata_json: Mapped[dict] = mapped_column(JSON, default=dict)


class AIConnection(Base):
    __tablename__ = "ai_connections"
    __table_args__ = (Index("idx_ai_connections_user_default", "user_id", "is_default"),)

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    provider: Mapped[str] = mapped_column(String(32), default="custom")
    label: Mapped[str] = mapped_column(String(120), default="")
    base_url: Mapped[str] = mapped_column(String(500), default="")
    model: Mapped[str] = mapped_column(String(200), default="")
    api_key_encrypted: Mapped[str | None] = mapped_column(Text, nullable=True)
    is_default: Mapped[bool] = mapped_column(Boolean, default=True)
    status: Mapped[str] = mapped_column(String(32), default="active")
    last_tested_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    last_test_status: Mapped[str | None] = mapped_column(String(32), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, onupdate=utcnow)
    metadata_json: Mapped[dict] = mapped_column(JSON, default=dict)


class RateLimitCounter(Base):
    __tablename__ = "rate_limit_counters"
    __table_args__ = (Index("idx_rate_limit_window", "window_start"),)

    key: Mapped[str] = mapped_column(String(255), primary_key=True)
    window_start: Mapped[int] = mapped_column(Integer, primary_key=True)
    count: Mapped[int] = mapped_column(Integer, default=0)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, onupdate=utcnow)


class LockfileRegeneration(Base):
    __tablename__ = "lockfile_regenerations"
    __table_args__ = (Index("idx_lockfile_regen_patch", "repository_id", "candidate_patch_id"),)

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    repository_id: Mapped[str] = mapped_column(ForeignKey("repositories.id", ondelete="CASCADE"), index=True)
    candidate_patch_id: Mapped[str] = mapped_column(ForeignKey("candidate_patches.id", ondelete="CASCADE"), index=True)
    finding_key: Mapped[str] = mapped_column(String(128), index=True)
    ecosystem: Mapped[str] = mapped_column(String(32), index=True)
    manager_tool: Mapped[str] = mapped_column(String(64), default="")
    tool_version: Mapped[str] = mapped_column(String(120), default="")
    status: Mapped[str] = mapped_column(String(32), default="QUEUED", index=True)  # GENERATED|FAILED|BLOCKED|UNEXPECTED_CHANGES|TIMED_OUT|APPROVED|REJECTED
    command_json: Mapped[list] = mapped_column(JSON, default=list)
    exit_code: Mapped[int | None] = mapped_column(Integer, nullable=True)
    timed_out: Mapped[bool] = mapped_column(Boolean, default=False)
    stdout_text: Mapped[str] = mapped_column(Text, default="")
    stderr_text: Mapped[str] = mapped_column(Text, default="")
    network_allowed: Mapped[bool] = mapped_column(Boolean, default=False)
    lockfiles_json: Mapped[list] = mapped_column(JSON, default=list)
    dependency_changes_json: Mapped[dict] = mapped_column(JSON, default=dict)
    unexpected_changes_json: Mapped[list] = mapped_column(JSON, default=list)
    lockfile_patch_text: Mapped[str] = mapped_column(Text, default="")
    lockfile_patch_sha256: Mapped[str] = mapped_column(String(64), default="")
    error_detail: Mapped[str] = mapped_column(Text, default="")
    created_by_user_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    approved_by_user_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    approved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    metadata_json: Mapped[dict] = mapped_column(JSON, default=dict)


class CIFailure(Base):
    __tablename__ = "ci_failures"
    __table_args__ = (
        UniqueConstraint("github_repo_id", "run_id", "run_attempt", name="uq_ci_failure_run"),
        Index("idx_ci_failures_repo_created", "repository_id", "created_at"),
    )

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    repository_id: Mapped[str | None] = mapped_column(ForeignKey("repositories.id", ondelete="CASCADE"), nullable=True, index=True)
    user_id: Mapped[str | None] = mapped_column(String(64), nullable=True, index=True)
    github_repo_id: Mapped[str] = mapped_column(String(64), index=True)
    github_full_name: Mapped[str] = mapped_column(String(512), default="")
    workflow_name: Mapped[str] = mapped_column(String(255), default="")
    run_id: Mapped[str] = mapped_column(String(64))
    run_attempt: Mapped[int] = mapped_column(Integer, default=1)
    head_branch: Mapped[str] = mapped_column(String(255), default="")
    head_sha: Mapped[str] = mapped_column(String(128), default="", index=True)
    conclusion: Mapped[str] = mapped_column(String(32), default="failure")
    html_url: Mapped[str] = mapped_column(Text, default="")
    status: Mapped[str] = mapped_column(String(32), default="RECORDED", index=True)  # RECORDED|CORRELATED
    classification: Mapped[str] = mapped_column(String(64), default="UNKNOWN")
    classification_basis: Mapped[str] = mapped_column(String(32), default="inferred")  # confirmed|inferred
    logs_fetched: Mapped[bool] = mapped_column(Boolean, default=False)
    log_excerpt: Mapped[str] = mapped_column(Text, default="")
    log_redacted: Mapped[bool] = mapped_column(Boolean, default=False)
    related_finding_keys_json: Mapped[list] = mapped_column(JSON, default=list)
    correlation_basis: Mapped[str | None] = mapped_column(String(64), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    metadata_json: Mapped[dict] = mapped_column(JSON, default=dict)


class Approval(Base):
    __tablename__ = "approvals"
    __table_args__ = (Index("idx_approvals_repo_patch", "repository_id", "candidate_patch_id"),)

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    repository_id: Mapped[str] = mapped_column(ForeignKey("repositories.id", ondelete="CASCADE"), index=True)
    candidate_patch_id: Mapped[str] = mapped_column(ForeignKey("candidate_patches.id", ondelete="CASCADE"), index=True)
    finding_key: Mapped[str] = mapped_column(String(128), index=True)
    decision: Mapped[str] = mapped_column(String(16), index=True)  # APPROVED|REJECTED
    note: Mapped[str] = mapped_column(Text, default="")
    verification_run_id: Mapped[str | None] = mapped_column(String(64), nullable=True, index=True)
    decided_by_user_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    metadata_json: Mapped[dict] = mapped_column(JSON, default=dict)


class PullRequest(Base):
    __tablename__ = "pull_requests"
    __table_args__ = (Index("idx_pull_requests_repo_patch", "repository_id", "candidate_patch_id"),)

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    repository_id: Mapped[str] = mapped_column(ForeignKey("repositories.id", ondelete="CASCADE"), index=True)
    candidate_patch_id: Mapped[str] = mapped_column(ForeignKey("candidate_patches.id", ondelete="CASCADE"), index=True)
    repair_plan_id: Mapped[str | None] = mapped_column(String(64), nullable=True, index=True)
    finding_key: Mapped[str] = mapped_column(String(128), index=True)
    status: Mapped[str] = mapped_column(String(32), default="PLANNED", index=True)  # PLANNED|OPEN|FAILED
    dry_run: Mapped[bool] = mapped_column(Boolean, default=False)
    provider_repo_full_name: Mapped[str] = mapped_column(String(512), default="")
    base_branch: Mapped[str] = mapped_column(String(255), default="")
    head_branch: Mapped[str] = mapped_column(String(255), default="")
    pr_number: Mapped[int | None] = mapped_column(Integer, nullable=True)
    pr_url: Mapped[str] = mapped_column(Text, default="")
    pr_title: Mapped[str] = mapped_column(Text, default="")
    pr_body: Mapped[str] = mapped_column(Text, default="")
    patch_sha256: Mapped[str] = mapped_column(String(64), default="")
    approval_id: Mapped[str | None] = mapped_column(String(64), nullable=True, index=True)
    error_detail: Mapped[str] = mapped_column(Text, default="")
    created_by_user_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    metadata_json: Mapped[dict] = mapped_column(JSON, default=dict)


class MaintenancePolicy(Base):
    __tablename__ = "maintenance_policies"

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    repository_id: Mapped[str] = mapped_column(ForeignKey("repositories.id", ondelete="CASCADE"), unique=True, index=True)
    notify_min_severity: Mapped[str | None] = mapped_column(String(16), nullable=True)
    webhook_enabled: Mapped[bool] = mapped_column(Boolean, default=False)
    webhook_url_encrypted: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, onupdate=utcnow)
    metadata_json: Mapped[dict] = mapped_column(JSON, default=dict)


class Notification(Base):
    __tablename__ = "notifications"
    __table_args__ = (Index("idx_notifications_repo_created", "repository_id", "created_at"),)

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    repository_id: Mapped[str] = mapped_column(ForeignKey("repositories.id", ondelete="CASCADE"), index=True)
    user_id: Mapped[str | None] = mapped_column(String(64), nullable=True, index=True)
    event_type: Mapped[str] = mapped_column(String(64), index=True)
    severity: Mapped[str | None] = mapped_column(String(16), nullable=True)
    title: Mapped[str] = mapped_column(Text, default="")
    body: Mapped[str] = mapped_column(Text, default="")
    payload_json: Mapped[dict] = mapped_column(JSON, default=dict)
    status: Mapped[str] = mapped_column(String(16), default="RECORDED", index=True)  # PENDING|SENT|FAILED|RECORDED
    error_detail: Mapped[str] = mapped_column(Text, default="")
    delivered_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    metadata_json: Mapped[dict] = mapped_column(JSON, default=dict)
