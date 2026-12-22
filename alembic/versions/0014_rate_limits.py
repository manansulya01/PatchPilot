"""shared rate limit counters

Revision ID: 0014_rate_limits
Revises: 0013_ai_connections
Create Date: 2026-12-21 01:00:00
"""
from __future__ import annotations

from alembic import op
import sqlalchemy as sa

revision = "0014_rate_limits"
down_revision = "0013_ai_connections"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "rate_limit_counters",
        sa.Column("key", sa.String(length=255), primary_key=True),
        sa.Column("window_start", sa.Integer(), primary_key=True),
        sa.Column("count", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("idx_rate_limit_window", "rate_limit_counters", ["window_start"])


def downgrade() -> None:
    op.drop_index("idx_rate_limit_window", table_name="rate_limit_counters")
    op.drop_table("rate_limit_counters")
