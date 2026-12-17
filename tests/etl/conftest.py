"""Fixtures for the ETL tests (card #41).

These tests run the real pipeline against LOCAL databases:
    staging   -> the stand-in database insightflow_staging (rebuilt from fixtures/clean_staging.sql)
    warehouse -> the local warehouse (facts, customers and etl_run_log are emptied)
Because they delete data, they refuse to run against anything else and are skipped
(not failed) when the databases are not reachable.
"""
import sys
from pathlib import Path

import pytest
from sqlalchemy import text

# Make the ETL package importable: <repo>/data-engineering/etl
REPO_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO_ROOT / "data-engineering"))

from etl import config  # noqa: E402  (import after the path is set)
from etl.db import staging_engine, warehouse_engine  # noqa: E402

FIXTURE_SQL = Path(__file__).parent / "fixtures" / "clean_staging.sql"
LOCAL_STAGING_DATABASE = "insightflow_staging"
RUN_1 = "11111111-1111-1111-1111-111111111111"   # 4 POS, 3 online, 3 inventory, 3 feedback
RUN_2 = "22222222-2222-2222-2222-222222222222"   # 1 POS sale (S000073)
RUN_BAD = "77777777-7777-7777-7777-777777777777"  # built by a test: 1 good sale + P005 stock


@pytest.fixture(scope="session")
def databases():
    """Skip all ETL tests unless both local test databases are reachable and safe to reset."""
    staging_url = staging_engine().url
    if staging_url.database != LOCAL_STAGING_DATABASE or staging_url.host != "localhost":
        pytest.skip(f"ETL tests only run against the local stand-in {LOCAL_STAGING_DATABASE} "
                    f"(STAGING_DATABASE_URL points to {staging_url.host}/{staging_url.database})")
    if warehouse_engine().url.host != "localhost":
        pytest.skip("ETL tests only run against a local warehouse")
    try:
        for engine in (staging_engine(), warehouse_engine()):
            with engine.connect():
                pass
    except Exception as error:  # noqa: BLE001 - any connection problem means "not available"
        pytest.skip(f"Test databases not reachable: {error.__class__.__name__}")


@pytest.fixture
def fresh(databases):
    """Rebuild staging from the fixture and empty the warehouse, before and after each test."""
    with staging_engine().begin() as conn:
        conn.exec_driver_sql(FIXTURE_SQL.read_text(encoding="utf-8"))
    empty_warehouse()
    yield
    empty_warehouse()


def empty_warehouse():
    """Facts first, then customers (foreign keys), then the run log."""
    with warehouse_engine().begin() as conn:
        for table in ("fact_sales", "fact_feedback", "fact_inventory", "dim_customer", "etl_run_log"):
            conn.execute(text(f"DELETE FROM {table}"))


def warehouse_value(sql: str, **params):
    """Run one query on the warehouse and return its single value."""
    with warehouse_engine().connect() as conn:
        return conn.execute(text(sql), params).scalar_one()


def add_staging_rows(sql: str):
    """Insert extra rows into the local staging stand-in (for failure tests)."""
    with staging_engine().begin() as conn:
        conn.execute(text(sql))
