"""per-user AI connections

Revision ID: 0013_ai_connections
Revises: 0012_verification_workers
Create Date: 2026-12-20 01:00:00
"""
from __future__ import annotations

from alembic import op
import sqlalchemy as sa

revision = "0013_ai_connections"
down_revision = "0012_verification_workers"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "ai_connections",
        sa.Column("id", sa.String(length=64), primary_key=True),
        sa.Column("user_id", sa.String(length=64), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
        sa.Column("provider", sa.String(length=32), nullable=False, server_default="custom"),
        sa.Column("label", sa.String(length=120), nullable=False),
        sa.Column("base_url", sa.String(length=500), nullable=False),
        sa.Column("model", sa.String(length=200), nullable=False),
        sa.Column("api_key_encrypted", sa.Text(), nullable=True),
        sa.Column("is_default", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("status", sa.String(length=32), nullable=False, server_default="active"),
        sa.Column("last_tested_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("last_test_status", sa.String(length=32), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("metadata_json", sa.JSON(), nullable=False),
    )
    op.create_index("ix_ai_connections_user_id", "ai_connections", ["user_id"])
    op.create_index("idx_ai_connections_user_default", "ai_connections", ["user_id", "is_default"])


def downgrade() -> None:
    op.drop_index("idx_ai_connections_user_default", table_name="ai_connections")
    op.drop_index("ix_ai_connections_user_id", table_name="ai_connections")
    op.drop_table("ai_connections")
