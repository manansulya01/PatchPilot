"""repair plans

Revision ID: 0006_repair_plans
Revises: 0005_webhook_reliability
Create Date: 2026-12-09 01:00:00
"""
from __future__ import annotations

from alembic import op
import sqlalchemy as sa

revision = "0006_repair_plans"
down_revision = "0005_webhook_reliability"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "repair_plans",
        sa.Column("id", sa.String(length=64), primary_key=True),
        sa.Column("repository_id", sa.String(length=64), sa.ForeignKey("repositories.id", ondelete="CASCADE"), nullable=False),
        sa.Column("finding_id", sa.String(length=64), nullable=True),
        sa.Column("finding_key", sa.String(length=128), nullable=False),
        sa.Column("investigation_id", sa.String(length=64), nullable=True),
        sa.Column("scan_id", sa.String(length=64), nullable=True),
        sa.Column("created_by_user_id", sa.String(length=64), nullable=True),
        sa.Column("status", sa.String(length=32), nullable=False, server_default="DRAFT"),
        sa.Column("schema_version", sa.String(length=16), nullable=False, server_default="1.0"),
        sa.Column("strategy", sa.String(length=32), nullable=False, server_default="manual_review"),
        sa.Column("actionable", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("title", sa.Text(), nullable=False),
        sa.Column("summary", sa.Text(), nullable=False),
        sa.Column("steps_json", sa.JSON(), nullable=False),
        sa.Column("checks_json", sa.JSON(), nullable=False),
        sa.Column("risks_json", sa.JSON(), nullable=False),
        sa.Column("blockers_json", sa.JSON(), nullable=False),
        sa.Column("unknowns_json", sa.JSON(), nullable=False),
        sa.Column("evidence_refs_json", sa.JSON(), nullable=False),
        sa.Column("rollback_plan", sa.Text(), nullable=False),
        sa.Column("verification_status", sa.String(length=32), nullable=False, server_default="NOT_RUN"),
        sa.Column("confidence", sa.String(length=16), nullable=False, server_default="MEDIUM"),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("metadata_json", sa.JSON(), nullable=False),
    )
    op.create_index("ix_repair_plans_repository_id", "repair_plans", ["repository_id"])
    op.create_index("ix_repair_plans_finding_id", "repair_plans", ["finding_id"])
    op.create_index("ix_repair_plans_finding_key", "repair_plans", ["finding_key"])
    op.create_index("ix_repair_plans_investigation_id", "repair_plans", ["investigation_id"])
    op.create_index("idx_repair_plans_repo_finding", "repair_plans", ["repository_id", "finding_key"])


def downgrade() -> None:
    op.drop_index("idx_repair_plans_repo_finding", table_name="repair_plans")
    op.drop_index("ix_repair_plans_investigation_id", table_name="repair_plans")
    op.drop_index("ix_repair_plans_finding_key", table_name="repair_plans")
    op.drop_index("ix_repair_plans_finding_id", table_name="repair_plans")
    op.drop_index("ix_repair_plans_repository_id", table_name="repair_plans")
    op.drop_table("repair_plans")
