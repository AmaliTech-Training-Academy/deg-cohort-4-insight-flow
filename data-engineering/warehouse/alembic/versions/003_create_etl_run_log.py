"""create etl run log

Revision ID: 003
Revises: 002
Create Date: 2026-12-15 19:41:16.816786

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

# revision identifiers, used by Alembic.
revision: str = '003'
down_revision: Union[str, Sequence[str], None] = '002'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Create etl_run_log: one row per pipeline run per warehouse table loaded."""
    op.create_table(
        "etl_run_log",
        sa.Column("run_id", sa.Uuid(), nullable=False),
        sa.Column("target_table", sa.Text(), nullable=False),
        sa.Column("status", sa.Text(), nullable=False),
        sa.Column("rows_read", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("rows_inserted", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("rows_updated", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("finished_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("error_message", sa.Text(), nullable=True),
        sa.PrimaryKeyConstraint("run_id", "target_table", name="pk_etl_run_log"),
        sa.CheckConstraint("status IN ('running', 'success', 'failed')", name="ck_etl_run_log_status"),
        sa.CheckConstraint(
            "rows_read >= 0 AND rows_inserted >= 0 AND rows_updated >= 0",
            name="ck_etl_run_log_counts_not_negative",
        ),
        sa.CheckConstraint(
            "rows_inserted + rows_updated <= rows_read",
            name="ck_etl_run_log_loaded_le_read",
        ),
        sa.CheckConstraint(
            "finished_at IS NULL OR finished_at >= started_at",
            name="ck_etl_run_log_times",
        ),
    )


def downgrade() -> None:
    """Drop etl_run_log."""
    op.drop_table("etl_run_log")
