"""maintenance policies and notifications

Revision ID: 0011_notifications
Revises: 0010_scan_schedules
Create Date: 2026-12-09 01:00:00
"""
from __future__ import annotations

from alembic import op
import sqlalchemy as sa

revision = "0011_notifications"
down_revision = "0010_scan_schedules"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "maintenance_policies",
        sa.Column("id", sa.String(length=64), primary_key=True),
        sa.Column("repository_id", sa.String(length=64), sa.ForeignKey("repositories.id", ondelete="CASCADE"), nullable=False),
        sa.Column("notify_min_severity", sa.String(length=16), nullable=True),
        sa.Column("webhook_enabled", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("webhook_url_encrypted", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("metadata_json", sa.JSON(), nullable=False),
        sa.UniqueConstraint("repository_id", name="uq_maintenance_policies_repository"),
    )
    op.create_index("ix_maintenance_policies_repository_id", "maintenance_policies", ["repository_id"])

    op.create_table(
        "notifications",
        sa.Column("id", sa.String(length=64), primary_key=True),
        sa.Column("repository_id", sa.String(length=64), sa.ForeignKey("repositories.id", ondelete="CASCADE"), nullable=False),
        sa.Column("user_id", sa.String(length=64), nullable=True),
        sa.Column("event_type", sa.String(length=64), nullable=False),
        sa.Column("severity", sa.String(length=16), nullable=True),
        sa.Column("title", sa.Text(), nullable=False),
        sa.Column("body", sa.Text(), nullable=False),
        sa.Column("payload_json", sa.JSON(), nullable=False),
        sa.Column("status", sa.String(length=16), nullable=False, server_default="RECORDED"),
        sa.Column("error_detail", sa.Text(), nullable=False),
        sa.Column("delivered_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("metadata_json", sa.JSON(), nullable=False),
    )
    op.create_index("ix_notifications_repository_id", "notifications", ["repository_id"])
    op.create_index("ix_notifications_user_id", "notifications", ["user_id"])
    op.create_index("ix_notifications_event_type", "notifications", ["event_type"])
    op.create_index("ix_notifications_status", "notifications", ["status"])
    op.create_index("idx_notifications_repo_created", "notifications", ["repository_id", "created_at"])


def downgrade() -> None:
    op.drop_index("idx_notifications_repo_created", table_name="notifications")
    op.drop_index("ix_notifications_status", table_name="notifications")
    op.drop_index("ix_notifications_event_type", table_name="notifications")
    op.drop_index("ix_notifications_user_id", table_name="notifications")
    op.drop_index("ix_notifications_repository_id", table_name="notifications")
    op.drop_table("notifications")
    op.drop_index("ix_maintenance_policies_repository_id", table_name="maintenance_policies")
    op.drop_table("maintenance_policies")
