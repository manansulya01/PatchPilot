"""verification runs

Revision ID: 0008_verification_runs
Revises: 0007_candidate_patches
Create Date: 2026-12-09 01:00:00
"""
from __future__ import annotations

from alembic import op
import sqlalchemy as sa

revision = "0008_verification_runs"
down_revision = "0007_candidate_patches"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "verification_runs",
        sa.Column("id", sa.String(length=64), primary_key=True),
        sa.Column("repository_id", sa.String(length=64), sa.ForeignKey("repositories.id", ondelete="CASCADE"), nullable=False),
        sa.Column("candidate_patch_id", sa.String(length=64), sa.ForeignKey("candidate_patches.id", ondelete="CASCADE"), nullable=False),
        sa.Column("repair_plan_id", sa.String(length=64), nullable=True),
        sa.Column("finding_key", sa.String(length=128), nullable=False),
        sa.Column("check_name", sa.String(length=64), nullable=False, server_default="pytest"),
        sa.Column("mode", sa.String(length=16), nullable=False, server_default="patched"),
        sa.Column("status", sa.String(length=32), nullable=False, server_default="QUEUED"),
        sa.Column("runner_kind", sa.String(length=64), nullable=False, server_default="not_run"),
        sa.Column("isolation_level", sa.String(length=64), nullable=False, server_default="none"),
        sa.Column("patch_sha256", sa.String(length=64), nullable=False),
        sa.Column("command_json", sa.JSON(), nullable=False),
        sa.Column("exit_code", sa.Integer(), nullable=True),
        sa.Column("timed_out", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("stdout_text", sa.Text(), nullable=False),
        sa.Column("stderr_text", sa.Text(), nullable=False),
        sa.Column("stdout_truncated", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("stderr_truncated", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("error_detail", sa.Text(), nullable=False),
        sa.Column("duration_ms", sa.Integer(), nullable=True),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("completed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("environment_json", sa.JSON(), nullable=False),
        sa.Column("triggered_by_user_id", sa.String(length=64), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("metadata_json", sa.JSON(), nullable=False),
    )
    op.create_index("ix_verification_runs_repository_id", "verification_runs", ["repository_id"])
    op.create_index("ix_verification_runs_candidate_patch_id", "verification_runs", ["candidate_patch_id"])
    op.create_index("ix_verification_runs_repair_plan_id", "verification_runs", ["repair_plan_id"])
    op.create_index("ix_verification_runs_finding_key", "verification_runs", ["finding_key"])
    op.create_index("ix_verification_runs_status", "verification_runs", ["status"])
    op.create_index("idx_verification_runs_repo_patch", "verification_runs", ["repository_id", "candidate_patch_id"])


def downgrade() -> None:
    op.drop_index("idx_verification_runs_repo_patch", table_name="verification_runs")
    op.drop_index("ix_verification_runs_status", table_name="verification_runs")
    op.drop_index("ix_verification_runs_finding_key", table_name="verification_runs")
    op.drop_index("ix_verification_runs_repair_plan_id", table_name="verification_runs")
    op.drop_index("ix_verification_runs_candidate_patch_id", table_name="verification_runs")
    op.drop_index("ix_verification_runs_repository_id", table_name="verification_runs")
    op.drop_table("verification_runs")
