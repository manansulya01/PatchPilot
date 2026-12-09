"""repository scan schedules

Revision ID: 0010_scan_schedules
Revises: 0009_approvals_pull_requests
Create Date: 2026-12-09 01:00:00
"""
from __future__ import annotations

from alembic import op
import sqlalchemy as sa

revision = "0010_scan_schedules"
down_revision = "0009_approvals_pull_requests"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("repositories", sa.Column("scan_schedule_enabled", sa.Boolean(), nullable=False, server_default=sa.false()))
    op.add_column("repositories", sa.Column("scan_interval_hours", sa.Integer(), nullable=False, server_default="24"))
    op.add_column("repositories", sa.Column("last_scheduled_scan_at", sa.DateTime(timezone=True), nullable=True))


def downgrade() -> None:
    op.drop_column("repositories", "last_scheduled_scan_at")
    op.drop_column("repositories", "scan_interval_hours")
    op.drop_column("repositories", "scan_schedule_enabled")
