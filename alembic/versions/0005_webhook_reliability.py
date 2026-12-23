"""webhook reliability

Revision ID: 0005_webhook_reliability
Revises: 0004_investigations
Create Date: 2026-12-08 00:00:00
"""
from __future__ import annotations

from alembic import op
import sqlalchemy as sa

revision = "0005_webhook_reliability"
down_revision = "0004_investigations"
branch_labels = None
depends_on = None


def upgrade() -> None:
    with op.batch_alter_table("webhook_deliveries") as batch:
        batch.add_column(sa.Column("next_attempt_at", sa.DateTime(timezone=True), nullable=True))
        batch.add_column(sa.Column("locked_at", sa.DateTime(timezone=True), nullable=True))
        batch.create_index("ix_webhook_deliveries_next_attempt_at", ["next_attempt_at"])


def downgrade() -> None:
    with op.batch_alter_table("webhook_deliveries") as batch:
        batch.drop_index("ix_webhook_deliveries_next_attempt_at")
        batch.drop_column("locked_at")
        batch.drop_column("next_attempt_at")
