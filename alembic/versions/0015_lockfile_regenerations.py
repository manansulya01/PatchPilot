"""lockfile regenerations

Revision ID: 0015_lockfile_regenerations
Revises: 0014_rate_limits
Create Date: 2026-12-21 01:00:00
"""
from __future__ import annotations

from alembic import op
import sqlalchemy as sa

revision = "0015_lockfile_regenerations"
down_revision = "0014_rate_limits"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "lockfile_regenerations",
        sa.Column("id", sa.String(length=64), primary_key=True),
        sa.Column("repository_id", sa.String(length=64), sa.ForeignKey("repositories.id", ondelete="CASCADE"), nullable=False),
        sa.Column("candidate_patch_id", sa.String(length=64), sa.ForeignKey("candidate_patches.id", ondelete="CASCADE"), nullable=False),
        sa.Column("finding_key", sa.String(length=128), nullable=False),
        sa.Column("ecosystem", sa.String(length=32), nullable=False),
        sa.Column("manager_tool", sa.String(length=64), nullable=False),
        sa.Column("tool_version", sa.String(length=120), nullable=False),
        sa.Column("status", sa.String(length=32), nullable=False, server_default="QUEUED"),
        sa.Column("command_json", sa.JSON(), nullable=False),
        sa.Column("exit_code", sa.Integer(), nullable=True),
        sa.Column("timed_out", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("stdout_text", sa.Text(), nullable=False),
        sa.Column("stderr_text", sa.Text(), nullable=False),
        sa.Column("network_allowed", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("lockfiles_json", sa.JSON(), nullable=False),
        sa.Column("dependency_changes_json", sa.JSON(), nullable=False),
        sa.Column("unexpected_changes_json", sa.JSON(), nullable=False),
        sa.Column("lockfile_patch_text", sa.Text(), nullable=False),
        sa.Column("lockfile_patch_sha256", sa.String(length=64), nullable=False),
        sa.Column("error_detail", sa.Text(), nullable=False),
        sa.Column("created_by_user_id", sa.String(length=64), nullable=True),
        sa.Column("approved_by_user_id", sa.String(length=64), nullable=True),
        sa.Column("approved_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("metadata_json", sa.JSON(), nullable=False),
    )
    op.create_index("ix_lockfile_regenerations_repository_id", "lockfile_regenerations", ["repository_id"])
    op.create_index("ix_lockfile_regenerations_candidate_patch_id", "lockfile_regenerations", ["candidate_patch_id"])
    op.create_index("ix_lockfile_regenerations_finding_key", "lockfile_regenerations", ["finding_key"])
    op.create_index("ix_lockfile_regenerations_ecosystem", "lockfile_regenerations", ["ecosystem"])
    op.create_index("ix_lockfile_regenerations_status", "lockfile_regenerations", ["status"])
    op.create_index("idx_lockfile_regen_patch", "lockfile_regenerations", ["repository_id", "candidate_patch_id"])


def downgrade() -> None:
    op.drop_index("idx_lockfile_regen_patch", table_name="lockfile_regenerations")
    op.drop_index("ix_lockfile_regenerations_status", table_name="lockfile_regenerations")
    op.drop_index("ix_lockfile_regenerations_ecosystem", table_name="lockfile_regenerations")
    op.drop_index("ix_lockfile_regenerations_finding_key", table_name="lockfile_regenerations")
    op.drop_index("ix_lockfile_regenerations_candidate_patch_id", table_name="lockfile_regenerations")
    op.drop_index("ix_lockfile_regenerations_repository_id", table_name="lockfile_regenerations")
    op.drop_table("lockfile_regenerations")
