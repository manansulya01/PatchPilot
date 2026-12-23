"""CI failures

Revision ID: 0016_ci_failures
Revises: 0015_lockfile_regenerations
Create Date: 2026-12-21 01:00:00
"""
from __future__ import annotations

from alembic import op
import sqlalchemy as sa

revision = "0016_ci_failures"
down_revision = "0015_lockfile_regenerations"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "ci_failures",
        sa.Column("id", sa.String(length=64), primary_key=True),
        sa.Column("repository_id", sa.String(length=64), sa.ForeignKey("repositories.id", ondelete="CASCADE"), nullable=True),
        sa.Column("user_id", sa.String(length=64), nullable=True),
        sa.Column("github_repo_id", sa.String(length=64), nullable=False),
        sa.Column("github_full_name", sa.String(length=512), nullable=False),
        sa.Column("workflow_name", sa.String(length=255), nullable=False),
        sa.Column("run_id", sa.String(length=64), nullable=False),
        sa.Column("run_attempt", sa.Integer(), nullable=False, server_default="1"),
        sa.Column("head_branch", sa.String(length=255), nullable=False),
        sa.Column("head_sha", sa.String(length=128), nullable=False),
        sa.Column("conclusion", sa.String(length=32), nullable=False),
        sa.Column("html_url", sa.Text(), nullable=False),
        sa.Column("status", sa.String(length=32), nullable=False, server_default="RECORDED"),
        sa.Column("classification", sa.String(length=64), nullable=False, server_default="UNKNOWN"),
        sa.Column("classification_basis", sa.String(length=32), nullable=False, server_default="inferred"),
        sa.Column("logs_fetched", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("log_excerpt", sa.Text(), nullable=False),
        sa.Column("log_redacted", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("related_finding_keys_json", sa.JSON(), nullable=False),
        sa.Column("correlation_basis", sa.String(length=64), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("metadata_json", sa.JSON(), nullable=False),
        sa.UniqueConstraint("github_repo_id", "run_id", "run_attempt", name="uq_ci_failure_run"),
    )
    op.create_index("ix_ci_failures_repository_id", "ci_failures", ["repository_id"])
    op.create_index("ix_ci_failures_user_id", "ci_failures", ["user_id"])
    op.create_index("ix_ci_failures_github_repo_id", "ci_failures", ["github_repo_id"])
    op.create_index("ix_ci_failures_head_sha", "ci_failures", ["head_sha"])
    op.create_index("ix_ci_failures_status", "ci_failures", ["status"])
    op.create_index("idx_ci_failures_repo_created", "ci_failures", ["repository_id", "created_at"])


def downgrade() -> None:
    op.drop_index("idx_ci_failures_repo_created", table_name="ci_failures")
    op.drop_index("ix_ci_failures_status", table_name="ci_failures")
    op.drop_index("ix_ci_failures_head_sha", table_name="ci_failures")
    op.drop_index("ix_ci_failures_github_repo_id", table_name="ci_failures")
    op.drop_index("ix_ci_failures_user_id", table_name="ci_failures")
    op.drop_index("ix_ci_failures_repository_id", table_name="ci_failures")
    op.drop_table("ci_failures")
