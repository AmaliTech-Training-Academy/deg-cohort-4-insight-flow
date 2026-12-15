"""create fact tables

Revision ID: 002
Revises: 001
Create Date: 2026-12-15 14:45:53.032708

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

# revision identifiers, used by Alembic.
revision: str = '002'
down_revision: Union[str, Sequence[str], None] = '001'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def lineage_columns() -> list[sa.Column]:
    """Columns every fact row carries: where it came from and which run loaded it.

    A function (not a shared list) because a Column object can belong to only one table.
    """
    return [
        sa.Column("source_name", sa.Text(), nullable=False),
        sa.Column("source_record_id", sa.Text(), nullable=False),
        sa.Column("run_id", sa.Uuid(), nullable=False),
        sa.Column("loaded_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
    ]


def upgrade() -> None:
    """Create the 3 fact tables, linked to the dimensions by foreign keys."""

    # fact_sales: grain = one sale line (one POS sale or one online order, one product each).
    op.create_table(
        "fact_sales",
        sa.Column("sales_key", sa.BigInteger(), sa.Identity(), primary_key=True),
        sa.Column("date_key", sa.Integer(), sa.ForeignKey("dim_date.date_key", name="fk_fact_sales_date"),
                  nullable=False),
        sa.Column("product_key", sa.Integer(), sa.ForeignKey("dim_product.product_key", name="fk_fact_sales_product"),
                  nullable=False),
        sa.Column("region_key", sa.Integer(), sa.ForeignKey("dim_region.region_key", name="fk_fact_sales_region"),
                  nullable=False),
        sa.Column("customer_key", sa.Integer(),
                  sa.ForeignKey("dim_customer.customer_key", name="fk_fact_sales_customer"), nullable=False),
        sa.Column("channel_key", sa.Integer(), sa.ForeignKey("dim_channel.channel_key", name="fk_fact_sales_channel"),
                  nullable=False),
        sa.Column("quantity", sa.Integer(), nullable=False),
        sa.Column("unit_price", sa.Numeric(10, 2), nullable=False),
        sa.Column("total_amount", sa.Numeric(12, 2), nullable=False),
        *lineage_columns(),
        sa.UniqueConstraint("source_name", "source_record_id", name="uq_fact_sales_source_record"),
        sa.CheckConstraint("quantity > 0", name="ck_fact_sales_quantity"),
        sa.CheckConstraint("unit_price >= 0", name="ck_fact_sales_unit_price"),
        sa.CheckConstraint("total_amount = quantity * unit_price", name="ck_fact_sales_total"),
    )

    # fact_feedback: grain = one feedback entry (no region in the source data).
    op.create_table(
        "fact_feedback",
        sa.Column("feedback_key", sa.BigInteger(), sa.Identity(), primary_key=True),
        sa.Column("date_key", sa.Integer(), sa.ForeignKey("dim_date.date_key", name="fk_fact_feedback_date"),
                  nullable=False),
        sa.Column("product_key", sa.Integer(),
                  sa.ForeignKey("dim_product.product_key", name="fk_fact_feedback_product"), nullable=False),
        sa.Column("customer_key", sa.Integer(),
                  sa.ForeignKey("dim_customer.customer_key", name="fk_fact_feedback_customer"), nullable=False),
        sa.Column("channel_key", sa.Integer(),
                  sa.ForeignKey("dim_channel.channel_key", name="fk_fact_feedback_channel"), nullable=False),
        sa.Column("rating", sa.SmallInteger(), nullable=False),
        sa.Column("comment", sa.Text(), nullable=True),
        *lineage_columns(),
        sa.UniqueConstraint("source_name", "source_record_id", name="uq_fact_feedback_source_record"),
        sa.CheckConstraint("rating BETWEEN 1 AND 5", name="ck_fact_feedback_rating"),
    )

    # fact_inventory: grain = one product, in one region, on one snapshot date (periodic snapshot).
    op.create_table(
        "fact_inventory",
        sa.Column("inventory_key", sa.BigInteger(), sa.Identity(), primary_key=True),
        sa.Column("date_key", sa.Integer(), sa.ForeignKey("dim_date.date_key", name="fk_fact_inventory_date"),
                  nullable=False),
        sa.Column("product_key", sa.Integer(),
                  sa.ForeignKey("dim_product.product_key", name="fk_fact_inventory_product"), nullable=False),
        sa.Column("region_key", sa.Integer(), sa.ForeignKey("dim_region.region_key", name="fk_fact_inventory_region"),
                  nullable=False),
        sa.Column("stock_on_hand", sa.Integer(), nullable=False),
        sa.Column("unit_cost", sa.Numeric(10, 2), nullable=False),
        sa.Column("stock_value", sa.Numeric(12, 2), nullable=False),
        *lineage_columns(),
        sa.UniqueConstraint("date_key", "product_key", "region_key", name="uq_fact_inventory_snapshot"),
        sa.CheckConstraint("stock_on_hand >= 0", name="ck_fact_inventory_stock"),
        sa.CheckConstraint("unit_cost >= 0", name="ck_fact_inventory_unit_cost"),
    )

    # Indexes on the foreign keys the 5 metrics filter and group by.
    # (PostgreSQL does not index foreign keys automatically.)
    op.create_index("ix_fact_sales_date_key", "fact_sales", ["date_key"])
    op.create_index("ix_fact_sales_product_key", "fact_sales", ["product_key"])
    op.create_index("ix_fact_sales_region_key", "fact_sales", ["region_key"])
    op.create_index("ix_fact_feedback_product_key", "fact_feedback", ["product_key"])
    op.create_index("ix_fact_inventory_product_key", "fact_inventory", ["product_key"])


def downgrade() -> None:
    """Drop the fact tables (their indexes are dropped with them)."""
    op.drop_table("fact_inventory")
    op.drop_table("fact_feedback")
    op.drop_table("fact_sales")
