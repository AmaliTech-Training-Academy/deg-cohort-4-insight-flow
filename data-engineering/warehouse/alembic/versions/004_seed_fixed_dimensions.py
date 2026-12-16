"""seed fixed dimensions

Revision ID: 004
Revises: 003
Create Date: 2026-12-15 19:49:16.073455

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

# revision identifiers, used by Alembic.
revision: str = '004'
down_revision: Union[str, Sequence[str], None] = '003'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

# Calendar range covered by dim_date. The generator uses the last 90 days,
# so 2025-2027 leaves plenty of room either side.
DATE_START = "2025-01-01"
DATE_END = "2027-12-31"

# Reference values from the staging contract (the single source of truth).
PRODUCTS = [
    {"product_code": "P001", "product_name": "Widget A", "category": "Widgets", "is_stocked": True},
    {"product_code": "P002", "product_name": "Widget B", "category": "Widgets", "is_stocked": True},
    {"product_code": "P003", "product_name": "Gadget X", "category": "Gadgets", "is_stocked": True},
    {"product_code": "P004", "product_name": "Gadget Y", "category": "Gadgets", "is_stocked": True},
    {"product_code": "P005", "product_name": "Service Pro", "category": "Services", "is_stocked": False},
]
REGIONS = [
    {"region_code": "GH-ACC", "region_name": "Ghana-Accra", "country": "Ghana"},
    {"region_code": "GH-KUM", "region_name": "Ghana-Kumasi", "country": "Ghana"},
    {"region_code": "RW-KGL", "region_name": "Rwanda-Kigali", "country": "Rwanda"},
    {"region_code": "RW-HUY", "region_name": "Rwanda-Huye", "country": "Rwanda"},
]
CHANNELS = [
    {"channel_code": "in_store", "channel_name": "In store"},
    {"channel_code": "online", "channel_name": "Online"},
]

# Lightweight table definitions: only the columns we insert (keys are generated).
dim_product = sa.table(
    "dim_product",
    sa.column("product_code", sa.Text),
    sa.column("product_name", sa.Text),
    sa.column("category", sa.Text),
    sa.column("is_stocked", sa.Boolean),
)
dim_region = sa.table(
    "dim_region",
    sa.column("region_code", sa.Text),
    sa.column("region_name", sa.Text),
    sa.column("country", sa.Text),
)
dim_channel = sa.table(
    "dim_channel",
    sa.column("channel_code", sa.Text),
    sa.column("channel_name", sa.Text),
)


def upgrade() -> None:
    """Fill the dimensions whose values are fixed and known in advance."""
    op.bulk_insert(dim_product, PRODUCTS)
    op.bulk_insert(dim_region, REGIONS)
    op.bulk_insert(dim_channel, CHANNELS)

    # One row per day, generated inside PostgreSQL.
    op.execute(
        f"""
        INSERT INTO dim_date (date_key, full_date, day, month, month_name, quarter,
                              year, day_of_week, day_name, is_weekend)
        SELECT TO_CHAR(d, 'YYYYMMDD')::INTEGER,
               d::DATE,
               EXTRACT(DAY FROM d),
               EXTRACT(MONTH FROM d),
               TO_CHAR(d, 'FMMonth'),
               EXTRACT(QUARTER FROM d),
               EXTRACT(YEAR FROM d),
               EXTRACT(ISODOW FROM d),
               TO_CHAR(d, 'FMDay'),
               EXTRACT(ISODOW FROM d) IN (6, 7)
        FROM generate_series('{DATE_START}'::DATE, '{DATE_END}'::DATE, INTERVAL '1 day') AS d
        """
    )


def downgrade() -> None:
    """Remove the seeded rows (fails on purpose if facts still point to them)."""
    op.execute(f"DELETE FROM dim_date WHERE full_date BETWEEN '{DATE_START}' AND '{DATE_END}'")
    op.execute("DELETE FROM dim_channel WHERE channel_code IN ('in_store', 'online')")
    op.execute("DELETE FROM dim_region WHERE region_code IN ('GH-ACC', 'GH-KUM', 'RW-KGL', 'RW-HUY')")
    op.execute("DELETE FROM dim_product WHERE product_code IN ('P001', 'P002', 'P003', 'P004', 'P005')")
