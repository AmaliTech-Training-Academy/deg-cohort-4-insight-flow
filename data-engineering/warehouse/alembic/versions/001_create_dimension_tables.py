"""create dimension tables

Revision ID: 001
Revises: 
Create Date: 2026-12-15 14:05:22.364062

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = '001'
down_revision: Union[str, Sequence[str], None] = None
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Create the 5 dimension tables of the star schema."""

    # dim_date: one row per calendar day. The key is the date as a number, e.g. 20261102.
    op.create_table(
        "dim_date",
        sa.Column("date_key", sa.Integer(), primary_key=True, autoincrement=False),
        sa.Column("full_date", sa.Date(), nullable=False),
        sa.Column("day", sa.SmallInteger(), nullable=False),
        sa.Column("month", sa.SmallInteger(), nullable=False),
        sa.Column("month_name", sa.Text(), nullable=False),
        sa.Column("quarter", sa.SmallInteger(), nullable=False),
        sa.Column("year", sa.SmallInteger(), nullable=False),
        sa.Column("day_of_week", sa.SmallInteger(), nullable=False),  # 1 = Monday ... 7 = Sunday
        sa.Column("day_name", sa.Text(), nullable=False),
        sa.Column("is_weekend", sa.Boolean(), nullable=False),
        sa.UniqueConstraint("full_date", name="uq_dim_date_full_date"),
        sa.CheckConstraint("month BETWEEN 1 AND 12", name="ck_dim_date_month"),
        sa.CheckConstraint("day_of_week BETWEEN 1 AND 7", name="ck_dim_date_day_of_week"),
    )

    # dim_product: the 5 products from the staging contract (P001-P005).
    op.create_table(
        "dim_product",
        sa.Column("product_key", sa.Integer(), sa.Identity(), primary_key=True),
        sa.Column("product_code", sa.Text(), nullable=False),
        sa.Column("product_name", sa.Text(), nullable=False),
        sa.Column("category", sa.Text(), nullable=False),
        sa.Column("is_stocked", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.UniqueConstraint("product_code", name="uq_dim_product_product_code"),
    )

    # dim_region: the 4 regions (GH-ACC, GH-KUM, RW-KGL, RW-HUY).
    op.create_table(
        "dim_region",
        sa.Column("region_key", sa.Integer(), sa.Identity(), primary_key=True),
        sa.Column("region_code", sa.Text(), nullable=False),
        sa.Column("region_name", sa.Text(), nullable=False),
        sa.Column("country", sa.Text(), nullable=False),
        sa.UniqueConstraint("region_code", name="uq_dim_region_region_code"),
    )

    # dim_customer: one row per customer_id (1000-9999), shared by all sources.
    op.create_table(
        "dim_customer",
        sa.Column("customer_key", sa.Integer(), sa.Identity(), primary_key=True),
        sa.Column("customer_id", sa.Integer(), nullable=False),
        sa.Column("first_seen_date", sa.Date(), nullable=True),
        sa.UniqueConstraint("customer_id", name="uq_dim_customer_customer_id"),
        sa.CheckConstraint("customer_id BETWEEN 1000 AND 9999", name="ck_dim_customer_customer_id"),
    )

    # dim_channel: in_store (POS) and online (orders API).
    op.create_table(
        "dim_channel",
        sa.Column("channel_key", sa.Integer(), sa.Identity(), primary_key=True),
        sa.Column("channel_code", sa.Text(), nullable=False),
        sa.Column("channel_name", sa.Text(), nullable=False),
        sa.UniqueConstraint("channel_code", name="uq_dim_channel_channel_code"),
    )


def downgrade() -> None:
    """Drop the dimension tables (reverse order of creation)."""
    op.drop_table("dim_channel")
    op.drop_table("dim_customer")
    op.drop_table("dim_region")
    op.drop_table("dim_product")
    op.drop_table("dim_date")
