"""approvals and pull requests

Revision ID: 0009_approvals_pull_requests
Revises: 0008_verification_runs
Create Date: 2026-12-09 01:00:00
"""
from __future__ import annotations

from alembic import op
import sqlalchemy as sa

revision = "0009_approvals_pull_requests"
down_revision = "0008_verification_runs"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "approvals",
        sa.Column("id", sa.String(length=64), primary_key=True),
        sa.Column("repository_id", sa.String(length=64), sa.ForeignKey("repositories.id", ondelete="CASCADE"), nullable=False),
        sa.Column("candidate_patch_id", sa.String(length=64), sa.ForeignKey("candidate_patches.id", ondelete="CASCADE"), nullable=False),
        sa.Column("finding_key", sa.String(length=128), nullable=False),
        sa.Column("decision", sa.String(length=16), nullable=False),
        sa.Column("note", sa.Text(), nullable=False),
        sa.Column("verification_run_id", sa.String(length=64), nullable=True),
        sa.Column("decided_by_user_id", sa.String(length=64), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("metadata_json", sa.JSON(), nullable=False),
    )
    op.create_index("ix_approvals_repository_id", "approvals", ["repository_id"])
    op.create_index("ix_approvals_candidate_patch_id", "approvals", ["candidate_patch_id"])
    op.create_index("ix_approvals_finding_key", "approvals", ["finding_key"])
    op.create_index("ix_approvals_decision", "approvals", ["decision"])
    op.create_index("ix_approvals_verification_run_id", "approvals", ["verification_run_id"])
    op.create_index("idx_approvals_repo_patch", "approvals", ["repository_id", "candidate_patch_id"])

    op.create_table(
        "pull_requests",
        sa.Column("id", sa.String(length=64), primary_key=True),
        sa.Column("repository_id", sa.String(length=64), sa.ForeignKey("repositories.id", ondelete="CASCADE"), nullable=False),
        sa.Column("candidate_patch_id", sa.String(length=64), sa.ForeignKey("candidate_patches.id", ondelete="CASCADE"), nullable=False),
        sa.Column("repair_plan_id", sa.String(length=64), nullable=True),
        sa.Column("finding_key", sa.String(length=128), nullable=False),
        sa.Column("status", sa.String(length=32), nullable=False, server_default="PLANNED"),
        sa.Column("dry_run", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("provider_repo_full_name", sa.String(length=512), nullable=False),
        sa.Column("base_branch", sa.String(length=255), nullable=False),
        sa.Column("head_branch", sa.String(length=255), nullable=False),
        sa.Column("pr_number", sa.Integer(), nullable=True),
        sa.Column("pr_url", sa.Text(), nullable=False),
        sa.Column("pr_title", sa.Text(), nullable=False),
        sa.Column("pr_body", sa.Text(), nullable=False),
        sa.Column("patch_sha256", sa.String(length=64), nullable=False),
        sa.Column("approval_id", sa.String(length=64), nullable=True),
        sa.Column("error_detail", sa.Text(), nullable=False),
        sa.Column("created_by_user_id", sa.String(length=64), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("metadata_json", sa.JSON(), nullable=False),
    )
    op.create_index("ix_pull_requests_repository_id", "pull_requests", ["repository_id"])
    op.create_index("ix_pull_requests_candidate_patch_id", "pull_requests", ["candidate_patch_id"])
    op.create_index("ix_pull_requests_repair_plan_id", "pull_requests", ["repair_plan_id"])
    op.create_index("ix_pull_requests_finding_key", "pull_requests", ["finding_key"])
    op.create_index("ix_pull_requests_status", "pull_requests", ["status"])
    op.create_index("ix_pull_requests_approval_id", "pull_requests", ["approval_id"])
    op.create_index("idx_pull_requests_repo_patch", "pull_requests", ["repository_id", "candidate_patch_id"])


def downgrade() -> None:
    op.drop_index("idx_pull_requests_repo_patch", table_name="pull_requests")
    op.drop_index("ix_pull_requests_approval_id", table_name="pull_requests")
    op.drop_index("ix_pull_requests_status", table_name="pull_requests")
    op.drop_index("ix_pull_requests_finding_key", table_name="pull_requests")
    op.drop_index("ix_pull_requests_repair_plan_id", table_name="pull_requests")
    op.drop_index("ix_pull_requests_candidate_patch_id", table_name="pull_requests")
    op.drop_index("ix_pull_requests_repository_id", table_name="pull_requests")
    op.drop_table("pull_requests")
    op.drop_index("idx_approvals_repo_patch", table_name="approvals")
    op.drop_index("ix_approvals_verification_run_id", table_name="approvals")
    op.drop_index("ix_approvals_decision", table_name="approvals")
    op.drop_index("ix_approvals_finding_key", table_name="approvals")
    op.drop_index("ix_approvals_candidate_patch_id", table_name="approvals")
    op.drop_index("ix_approvals_repository_id", table_name="approvals")
    op.drop_table("approvals")
