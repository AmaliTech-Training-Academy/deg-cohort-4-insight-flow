"""Fixtures for the reconciliation tests: reconcile_run on real local databases.

Same local databases and safety checks as the ETL tests (tests/etl/conftest.py): the
staging stand-in insightflow_staging and the local warehouse. Skipped, not failed, when
they are not reachable.

Staging = David's fixture (tests/etl/fixtures/clean_staging.sql, run 1111 with clean rows)
+ the raw tables and rejected_records (fixtures/raw_staging.sql). For run 1111 every clean
row also gets its raw row (as text, the way ingestion stores it), and one bad POS sale is
received and rejected, so: raw = clean + rejected.
"""
import sys
from pathlib import Path

import pytest
from sqlalchemy import text

# Make the ETL and quality packages importable: <repo>/data-engineering
REPO_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO_ROOT / "data-engineering"))

from etl.db import staging_engine

# David's fixtures and helpers: the local databases check, the warehouse reset, run 1111
from tests.etl.conftest import (  # noqa: F401
    FIXTURE_SQL,
    RUN_1,
    databases,
    empty_warehouse,
)

RAW_SQL = Path(__file__).parent / "fixtures" / "raw_staging.sql"

# raw table -> (clean table, source name, business columns)
RAW_FROM_CLEAN = {
    "raw_pos_sales": ("clean_pos_sales", "pos_csv",
                      ("sale_id, sale_date, product_code, region_code, customer_id, quantity, "
                       "unit_price")),
    "raw_online_orders": ("clean_online_orders", "orders_api",
                          ("order_id, order_date, product_code, region_code, customer_id, "
                           "quantity, unit_price, order_status")),
    "raw_inventory": ("clean_inventory", "inventory_db",
                      "snapshot_date, product_code, region_code, stock_on_hand, unit_cost"),
    "raw_feedback": ("clean_feedback", "feedback_csv",
                     ("feedback_id, feedback_date, customer_id, product_code, rating, channel, "
                      "comment")),
}

REJECTED_SALE = """
INSERT INTO staging.raw_pos_sales
    (run_id, source_name, source_record_id, sale_id, sale_date, product_code, region_code,
     customer_id, quantity, unit_price)
VALUES (:run, 'pos_csv', 'S000500', 'S000500', '2026-11-02', 'P999', 'GH-ACC', '4821', '1',
        '10.00');
INSERT INTO staging.rejected_records
    (run_id, source_name, source_record_id, rule, reason, raw_payload)
VALUES (:run, 'pos_csv', 'S000500', 'unknown_code', 'product_code ''P999'' is not a known code',
        '{"sale_id": "S000500", "product_code": "P999"}');
"""


@pytest.fixture
def staging(databases):  # noqa: F811 - the fixture imported above
    """Run 1111 ingested and validated (raw, clean, rejected); the warehouse emptied."""
    with staging_engine().begin() as conn:
        conn.exec_driver_sql(FIXTURE_SQL.read_text(encoding="utf-8"))
        conn.exec_driver_sql(RAW_SQL.read_text(encoding="utf-8"))
        for raw_table, (clean_table, source_name, columns) in RAW_FROM_CLEAN.items():
            as_text = ", ".join(f"{c.strip()}::text" for c in columns.split(","))
            conn.execute(text(
                f"INSERT INTO staging.{raw_table} (run_id, source_name, source_record_id, "
                f"{columns}) SELECT run_id, :source, source_record_id, {as_text} "
                f"FROM staging.{clean_table} WHERE run_id = :run"
            ), {"run": RUN_1, "source": source_name})
        for statement in REJECTED_SALE.split(";"):
            if statement.strip():
                conn.execute(text(statement), {"run": RUN_1})
        # The backend validated the run and queued it: the worker only takes 'validated'.
        conn.execute(text("UPDATE staging.pipeline_runs SET status = 'validated' "
                          "WHERE run_id = :run"), {"run": RUN_1})
    empty_warehouse()
    yield
    empty_warehouse()


def run_sql(engine, sql: str, **params):
    """Change test data in staging or the warehouse."""
    with engine.begin() as conn:
        conn.execute(text(sql), params)


def run_value(sql: str, **params):
    with staging_engine().connect() as conn:
        return conn.execute(text(sql), params).scalar()
