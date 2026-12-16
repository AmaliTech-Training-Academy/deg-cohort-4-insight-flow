"""Database connections for the ETL, and a health check of the warehouse.

One SQLAlchemy engine per database, created the first time it is needed and
then reused (an engine keeps a small pool of open connections).
"""
from functools import cache

from sqlalchemy import create_engine, text
from sqlalchemy.engine import Engine

from etl import config

# Rows that migration 004 seeds. If a count differs, the migrations were not run
# (or not on this database), so the ETL must not start.
EXPECTED_SEED_ROWS = {
    "dim_date": 1095,
    "dim_product": 5,
    "dim_region": 4,
    "dim_channel": 2,
}
EXPECTED_ALEMBIC_VERSION = "004"


@cache
def warehouse_engine() -> Engine:
    """Engine for the warehouse (the star schema). Created once, then reused."""
    return create_engine(config.WAREHOUSE_DATABASE_URL, pool_pre_ping=True)


@cache
def staging_engine() -> Engine:
    """Engine for the staging database (Prince's clean_* tables). Created once, then reused."""
    return create_engine(config.STAGING_DATABASE_URL, pool_pre_ping=True)


def check_warehouse() -> dict:
    """Check the warehouse is migrated and seeded. Returns the row counts.

    Raises RuntimeError with a clear message if something is missing.
    """
    with warehouse_engine().connect() as conn:
        version = conn.execute(text("SELECT version_num FROM alembic_version")).scalar_one()
        if version != EXPECTED_ALEMBIC_VERSION:
            raise RuntimeError(
                f"Warehouse is at migration {version}, expected {EXPECTED_ALEMBIC_VERSION}. "
                "Run 'alembic upgrade head' in data-engineering/warehouse."
            )
        # Table names come from our own constant above, never from user input.
        counts = {
            table: conn.execute(text(f"SELECT COUNT(*) FROM {table}")).scalar_one()
            for table in EXPECTED_SEED_ROWS
        }

    wrong = {t: n for t, n in counts.items() if n != EXPECTED_SEED_ROWS[t]}
    if wrong:
        raise RuntimeError(f"Seed rows missing or extra: {wrong}, expected {EXPECTED_SEED_ROWS}")
    return counts


if __name__ == "__main__":
    print("Warehouse:", config.WAREHOUSE_DATABASE_URL.split("@")[1])
    print("Migration:", EXPECTED_ALEMBIC_VERSION, "| seed rows:", check_warehouse())
    print("Warehouse OK")
