"""verification worker leases

Revision ID: 0012_verification_workers
Revises: 0011_notifications
Create Date: 2026-12-20 01:00:00
"""
from __future__ import annotations

from alembic import op
import sqlalchemy as sa

revision = "0012_verification_workers"
down_revision = "0011_notifications"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("verification_runs", sa.Column("worker_id", sa.String(length=128), nullable=True))
    op.add_column("verification_runs", sa.Column("lease_expires_at", sa.DateTime(timezone=True), nullable=True))
    op.add_column("verification_runs", sa.Column("heartbeat_at", sa.DateTime(timezone=True), nullable=True))
    op.add_column("verification_runs", sa.Column("attempt_count", sa.Integer(), nullable=False, server_default="0"))
    op.add_column("verification_runs", sa.Column("max_attempts", sa.Integer(), nullable=False, server_default="3"))
    op.create_index("ix_verification_runs_worker_id", "verification_runs", ["worker_id"])
    op.create_index("ix_verification_runs_lease_expires_at", "verification_runs", ["lease_expires_at"])


def downgrade() -> None:
    op.drop_index("ix_verification_runs_lease_expires_at", table_name="verification_runs")
    op.drop_index("ix_verification_runs_worker_id", table_name="verification_runs")
    op.drop_column("verification_runs", "max_attempts")
    op.drop_column("verification_runs", "attempt_count")
    op.drop_column("verification_runs", "heartbeat_at")
    op.drop_column("verification_runs", "lease_expires_at")
    op.drop_column("verification_runs", "worker_id")
