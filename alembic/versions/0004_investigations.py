"""investigations

Revision ID: 0004_investigations
Revises: 0003_github_integration
Create Date: 2026-12-06 01:00:00
"""
from __future__ import annotations

from alembic import op
import sqlalchemy as sa

revision = "0004_investigations"
down_revision = "0003_github_integration"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "investigations",
        sa.Column("id", sa.String(length=64), primary_key=True),
        sa.Column("repository_id", sa.String(length=64), sa.ForeignKey("repositories.id", ondelete="CASCADE"), nullable=False),
        sa.Column("finding_id", sa.String(length=64), nullable=True),
        sa.Column("finding_key", sa.String(length=128), nullable=False),
        sa.Column("scan_id", sa.String(length=64), nullable=True),
        sa.Column("created_by_user_id", sa.String(length=64), nullable=True),
        sa.Column("status", sa.String(length=32), nullable=False, server_default="COMPLETED"),
        sa.Column("schema_version", sa.String(length=16), nullable=False, server_default="1.0"),
        sa.Column("summary", sa.Text(), nullable=False),
        sa.Column("facts_json", sa.JSON(), nullable=False),
        sa.Column("evidence_json", sa.JSON(), nullable=False),
        sa.Column("hypotheses_json", sa.JSON(), nullable=False),
        sa.Column("recommendations_json", sa.JSON(), nullable=False),
        sa.Column("unknowns_json", sa.JSON(), nullable=False),
        sa.Column("confidence", sa.String(length=16), nullable=False, server_default="MEDIUM"),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("metadata_json", sa.JSON(), nullable=False),
    )
    op.create_index("ix_investigations_repository_id", "investigations", ["repository_id"])
    op.create_index("ix_investigations_finding_id", "investigations", ["finding_id"])
    op.create_index("ix_investigations_finding_key", "investigations", ["finding_key"])
    op.create_index("idx_investigations_repo_finding", "investigations", ["repository_id", "finding_key"])


def downgrade() -> None:
    op.drop_index("idx_investigations_repo_finding", table_name="investigations")
    op.drop_index("ix_investigations_finding_key", table_name="investigations")
    op.drop_index("ix_investigations_finding_id", table_name="investigations")
    op.drop_index("ix_investigations_repository_id", table_name="investigations")
    op.drop_table("investigations")
