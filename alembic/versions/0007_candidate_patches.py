"""candidate patches

Revision ID: 0007_candidate_patches
Revises: 0006_repair_plans
Create Date: 2026-12-09 01:00:00
"""
from __future__ import annotations

from alembic import op
import sqlalchemy as sa

revision = "0007_candidate_patches"
down_revision = "0006_repair_plans"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "candidate_patches",
        sa.Column("id", sa.String(length=64), primary_key=True),
        sa.Column("repository_id", sa.String(length=64), sa.ForeignKey("repositories.id", ondelete="CASCADE"), nullable=False),
        sa.Column("repair_plan_id", sa.String(length=64), sa.ForeignKey("repair_plans.id", ondelete="CASCADE"), nullable=False),
        sa.Column("finding_id", sa.String(length=64), nullable=True),
        sa.Column("finding_key", sa.String(length=128), nullable=False),
        sa.Column("investigation_id", sa.String(length=64), nullable=True),
        sa.Column("status", sa.String(length=32), nullable=False, server_default="GENERATED"),
        sa.Column("component", sa.String(length=255), nullable=False),
        sa.Column("installed_version", sa.String(length=128), nullable=True),
        sa.Column("target_version", sa.String(length=128), nullable=True),
        sa.Column("patch_text", sa.Text(), nullable=False),
        sa.Column("patch_sha256", sa.String(length=64), nullable=False),
        sa.Column("changed_files_json", sa.JSON(), nullable=False),
        sa.Column("base_commit_sha", sa.String(length=128), nullable=True),
        sa.Column("validation_json", sa.JSON(), nullable=False),
        sa.Column("created_by_user_id", sa.String(length=64), nullable=True),
        sa.Column("discarded_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("discard_reason", sa.Text(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("metadata_json", sa.JSON(), nullable=False),
    )
    op.create_index("ix_candidate_patches_repository_id", "candidate_patches", ["repository_id"])
    op.create_index("ix_candidate_patches_repair_plan_id", "candidate_patches", ["repair_plan_id"])
    op.create_index("ix_candidate_patches_finding_id", "candidate_patches", ["finding_id"])
    op.create_index("ix_candidate_patches_finding_key", "candidate_patches", ["finding_key"])
    op.create_index("ix_candidate_patches_status", "candidate_patches", ["status"])
    op.create_index("ix_candidate_patches_patch_sha256", "candidate_patches", ["patch_sha256"])
    op.create_index("idx_candidate_patches_repo_finding", "candidate_patches", ["repository_id", "finding_key"])


def downgrade() -> None:
    op.drop_index("idx_candidate_patches_repo_finding", table_name="candidate_patches")
    op.drop_index("ix_candidate_patches_patch_sha256", table_name="candidate_patches")
    op.drop_index("ix_candidate_patches_status", table_name="candidate_patches")
    op.drop_index("ix_candidate_patches_finding_key", table_name="candidate_patches")
    op.drop_index("ix_candidate_patches_finding_id", table_name="candidate_patches")
    op.drop_index("ix_candidate_patches_repair_plan_id", table_name="candidate_patches")
    op.drop_index("ix_candidate_patches_repository_id", table_name="candidate_patches")
    op.drop_table("candidate_patches")
