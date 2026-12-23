"""durable scan jobs

Revision ID: 0002_durable_scan_jobs
Revises: 0001_baseline
Create Date: 2026-12-02 01:00:00
"""
from __future__ import annotations

from alembic import op
import sqlalchemy as sa

revision = "0002_durable_scan_jobs"
down_revision = "0001_baseline"
branch_labels = None
depends_on = None


def upgrade() -> None:
    with op.batch_alter_table("scans") as batch:
        batch.add_column(sa.Column("requested_by_user_id", sa.String(length=64), nullable=True))
        batch.add_column(sa.Column("updated_at", sa.DateTime(timezone=True), nullable=True))
        batch.add_column(sa.Column("claimed_at", sa.DateTime(timezone=True), nullable=True))
        batch.add_column(sa.Column("heartbeat_at", sa.DateTime(timezone=True), nullable=True))
        batch.add_column(sa.Column("worker_id", sa.String(length=128), nullable=True))
        batch.add_column(sa.Column("attempt_count", sa.Integer(), nullable=False, server_default="0"))
        batch.add_column(sa.Column("max_attempts", sa.Integer(), nullable=False, server_default="2"))
        batch.add_column(sa.Column("params_json", sa.JSON(), nullable=False, server_default=sa.text("'{}'")))
        batch.create_index("ix_scans_requested_by_user_id", ["requested_by_user_id"])
        batch.create_index("idx_scans_status_started", ["status", "started_at"])

    op.execute("UPDATE scans SET updated_at = started_at WHERE updated_at IS NULL")
    with op.batch_alter_table("scans") as batch:
        batch.alter_column("updated_at", existing_type=sa.DateTime(timezone=True), nullable=False)


def downgrade() -> None:
    with op.batch_alter_table("scans") as batch:
        batch.drop_index("idx_scans_status_started")
        batch.drop_index("ix_scans_requested_by_user_id")
        batch.drop_column("params_json")
        batch.drop_column("max_attempts")
        batch.drop_column("attempt_count")
        batch.drop_column("worker_id")
        batch.drop_column("heartbeat_at")
        batch.drop_column("claimed_at")
        batch.drop_column("updated_at")
        batch.drop_column("requested_by_user_id")
