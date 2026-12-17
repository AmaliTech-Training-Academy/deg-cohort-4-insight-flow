"""Card #41 - ETL tests: one pipeline run, from clean staging rows to the warehouse (US-06, US-07).

Runs David's run_pipeline(run_id) (data-engineering/etl) on QA's OWN test rows, with
expected values worked out by hand below. Only QA data is deleted: the QA runs, every
fact row whose source_record_id starts with "QA-", and the QA customers (ids 9901-9907).

Needs two LOCAL databases:
    WAREHOUSE_DATABASE_URL  the warehouse (David's migrations applied)
    STAGING_DATABASE_URL    a stand-in staging database (name must contain "staging")
Skips until David's etl package is in this checkout.

QA test data (run A):
    sales     in_store  QA-S1  P001 GH-ACC cust 9901  2 x 24.50 =  49.00
              in_store  QA-S2  P003 RW-KGL cust 9902  1 x 49.90 =  49.90
              in_store  QA-S3  P002 RW-HUY cust 9903  3 x 35.00 = 105.00
              online    QA-O1  P004 GH-KUM cust 9904  2 x 45.00 =  90.00
              online    QA-O2  P005 GH-ACC cust 9901  1 x 120.00 = 120.00
              -> 5 rows, 9 units, revenue 413.90
    feedback  QA-F1 rating 5 "Great", QA-F2 rating 2 with NO comment  -> 2 rows
    inventory P001 GH-ACC 10 x 12.00 = 120.00, P002 RW-HUY 4 x 18.00 = 72.00 -> 192.00
              (snapshot date 2027-06-01: outside Prince's window, so it never touches his rows)
    customers 9901, 9902, 9903, 9904, 9905 -> 5 distinct
"""
import importlib
import os
import sys
from decimal import Decimal
from pathlib import Path

import pytest
from sqlalchemy import create_engine, text

pytestmark = pytest.mark.etl

REPO = Path(__file__).parents[3]
RUN_A = "a0a0a0a0-0000-4000-8000-000000000001"
RUN_B = "a0a0a0a0-0000-4000-8000-000000000002"   # another run: 1 sale only
RUN_BAD = "a0a0a0a0-0000-4000-8000-000000000003"  # 1 good sale + stock for a service (P005)
QA_RUNS = (RUN_A, RUN_B, RUN_BAD)
QA_CUSTOMERS = (9901, 9902, 9903, 9904, 9905, 9906, 9907)
FACTS = ("fact_sales", "fact_feedback", "fact_inventory")

STAGING_TABLES = """
CREATE SCHEMA IF NOT EXISTS staging;
CREATE TABLE IF NOT EXISTS staging.clean_pos_sales (
    run_id UUID NOT NULL, source_name TEXT NOT NULL DEFAULT 'pos_csv',
    source_record_id TEXT NOT NULL, ingested_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    sale_id TEXT NOT NULL, sale_date DATE NOT NULL, product_code TEXT NOT NULL,
    region_code TEXT NOT NULL, customer_id INTEGER NOT NULL, quantity INTEGER NOT NULL,
    unit_price NUMERIC(10, 2) NOT NULL);
CREATE TABLE IF NOT EXISTS staging.clean_online_orders (
    run_id UUID NOT NULL, source_name TEXT NOT NULL DEFAULT 'orders_api',
    source_record_id TEXT NOT NULL, ingested_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    order_id TEXT NOT NULL, order_date DATE NOT NULL, product_code TEXT NOT NULL,
    region_code TEXT NOT NULL, customer_id INTEGER NOT NULL, quantity INTEGER NOT NULL,
    unit_price NUMERIC(10, 2) NOT NULL, order_status TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS staging.clean_inventory (
    run_id UUID NOT NULL, source_name TEXT NOT NULL DEFAULT 'inventory_db',
    source_record_id TEXT NOT NULL, ingested_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    snapshot_date DATE NOT NULL, product_code TEXT NOT NULL, region_code TEXT NOT NULL,
    stock_on_hand INTEGER NOT NULL, unit_cost NUMERIC(10, 2) NOT NULL);
CREATE TABLE IF NOT EXISTS staging.clean_feedback (
    run_id UUID NOT NULL, source_name TEXT NOT NULL DEFAULT 'feedback_csv',
    source_record_id TEXT NOT NULL, ingested_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    feedback_id TEXT NOT NULL, feedback_date DATE NOT NULL, customer_id INTEGER NOT NULL,
    product_code TEXT NOT NULL, rating SMALLINT NOT NULL, channel TEXT NOT NULL, comment TEXT);
"""

QA_ROWS = f"""
INSERT INTO staging.clean_pos_sales (run_id, source_record_id, sale_id, sale_date, product_code,
                                     region_code, customer_id, quantity, unit_price) VALUES
 ('{RUN_A}', 'QA-S1', 'QA-S1', '2026-10-01', 'P001', 'GH-ACC', 9901, 2, 24.50),
 ('{RUN_A}', 'QA-S2', 'QA-S2', '2026-10-02', 'P003', 'RW-KGL', 9902, 1, 49.90),
 ('{RUN_A}', 'QA-S3', 'QA-S3', '2026-10-02', 'P002', 'RW-HUY', 9903, 3, 35.00),
 ('{RUN_B}', 'QA-S9', 'QA-S9', '2026-10-06', 'P001', 'GH-KUM', 9906, 1, 24.50),
 ('{RUN_BAD}', 'QA-S8', 'QA-S8', '2026-10-07', 'P002', 'GH-ACC', 9907, 1, 35.00);
INSERT INTO staging.clean_online_orders (run_id, source_record_id, order_id, order_date, product_code,
                                         region_code, customer_id, quantity, unit_price, order_status) VALUES
 ('{RUN_A}', 'QA-O1', 'QA-O1', '2026-10-03', 'P004', 'GH-KUM', 9904, 2, 45.00, 'completed'),
 ('{RUN_A}', 'QA-O2', 'QA-O2', '2026-10-03', 'P005', 'GH-ACC', 9901, 1, 120.00, 'completed');
INSERT INTO staging.clean_feedback (run_id, source_record_id, feedback_id, feedback_date, customer_id,
                                    product_code, rating, channel, comment) VALUES
 ('{RUN_A}', 'QA-F1', 'QA-F1', '2026-10-04', 9905, 'P001', 5, 'in_store', 'Great'),
 ('{RUN_A}', 'QA-F2', 'QA-F2', '2026-10-05', 9902, 'P003', 2, 'online', NULL);
INSERT INTO staging.clean_inventory (run_id, source_record_id, snapshot_date, product_code,
                                     region_code, stock_on_hand, unit_cost) VALUES
 ('{RUN_A}', '2027-06-01|P001|GH-ACC', '2027-06-01', 'P001', 'GH-ACC', 10, 12.00),
 ('{RUN_A}', '2027-06-01|P002|RW-HUY', '2027-06-01', 'P002', 'RW-HUY', 4, 18.00),
 ('{RUN_BAD}', '2026-10-07|P005|GH-ACC', '2026-10-07', 'P005', 'GH-ACC', 10, 60.00);
"""


# ---------- setup ----------

@pytest.fixture(scope="module")
def engines():
    """Both local databases, or skip. Refuses anything that is not a local test database."""
    wh_url = os.getenv("WAREHOUSE_URL") or os.getenv("WAREHOUSE_DATABASE_URL")  # WAREHOUSE_URL first: in CI, .env also sets WAREHOUSE_DATABASE_URL (the Docker-internal address)
    st_url = os.getenv("STAGING_DATABASE_URL")
    if not (wh_url and st_url):
        pytest.skip("WAREHOUSE_DATABASE_URL and STAGING_DATABASE_URL must both be set")
    wh, st = create_engine(wh_url), create_engine(st_url)
    if "staging" not in (st.url.database or "") or {wh.url.host, st.url.host} != {"localhost"}:
        pytest.skip("Pipeline tests only run on a LOCAL warehouse and a LOCAL '...staging' database")
    yield wh, st
    wh.dispose(); st.dispose()


@pytest.fixture(scope="module")
def run_pipeline(engines):
    """David's run_pipeline, or skip until his etl package is in this checkout."""
    if not (REPO / "data-engineering" / "etl" / "pipeline.py").exists():
        pytest.skip("data-engineering/etl not here yet (David's branch feature/etl-pipeline not merged)")
    sys.path.insert(0, str(REPO / "data-engineering"))
    return importlib.import_module("etl.pipeline").run_pipeline


def remove_qa_data(wh, st):
    """Delete ONLY the QA runs and QA customers, nothing else."""
    runs = ", ".join(f"'{r}'" for r in QA_RUNS)
    customers = ", ".join(str(c) for c in QA_CUSTOMERS)
    with st.begin() as conn:
        for table in ("clean_pos_sales", "clean_online_orders", "clean_feedback", "clean_inventory"):
            conn.execute(text(f"DELETE FROM staging.{table} WHERE run_id IN ({runs})"))
    with wh.begin() as conn:
        for table in FACTS:
            # QA-... rows can also come from the ingestion tests' runs (same ids, real pipeline)
            conn.execute(text(f"DELETE FROM {table} WHERE run_id IN ({runs}) "
                              f"OR source_record_id LIKE 'QA-%' OR source_record_id LIKE '2027-06-01|%'"))
        conn.execute(text(f"DELETE FROM etl_run_log WHERE run_id IN ({runs})"))
        conn.execute(text(f"DELETE FROM dim_customer WHERE customer_id IN ({customers})"))


@pytest.fixture
def staged(engines, run_pipeline):
    """Fresh QA rows in staging and no QA data in the warehouse, before and after each test."""
    wh, st = engines
    with st.begin() as conn:
        conn.exec_driver_sql(STAGING_TABLES)
    remove_qa_data(wh, st)
    with st.begin() as conn:
        conn.exec_driver_sql(QA_ROWS)
    yield wh
    remove_qa_data(wh, st)


def value(wh, sql, **params):
    with wh.connect() as conn:
        return conn.execute(text(sql), params).scalar_one()


def log(wh, run):
    with wh.connect() as conn:
        rows = conn.execute(text("SELECT target_table, status, rows_read, rows_inserted, error_message "
                                 "FROM etl_run_log WHERE run_id = :run"), {"run": run}).mappings().all()
    return {r["target_table"]: r for r in rows}


# ---------- ETL-01: the run log ----------

def test_etl01a_run_logs_every_table_as_success_with_counts(staged, run_pipeline):
    run_pipeline(RUN_A)
    entries = log(staged, RUN_A)
    assert set(entries) == {"dim_customer", "fact_sales", "fact_feedback", "fact_inventory"}
    assert all(e["status"] == "success" for e in entries.values()), entries
    inserted = {table: e["rows_inserted"] for table, e in entries.items()}
    assert inserted == {"dim_customer": 5, "fact_sales": 5, "fact_feedback": 2, "fact_inventory": 2}


def test_etl01b_failing_load_is_logged_failed_and_rolled_back(staged, run_pipeline):
    with pytest.raises(Exception):
        run_pipeline(RUN_BAD)            # stock for P005 (a service) must not load
    entries = log(staged, RUN_BAD)
    for table in FACTS:
        assert entries[table]["status"] == "failed", table
        assert entries[table]["error_message"], f"{table} failed without saying why"
    assert value(staged, "SELECT COUNT(*) FROM fact_sales WHERE run_id = :r", r=RUN_BAD) == 0, \
        "the good sale of a failed run must be rolled back too"


def test_etl01c_bad_run_id_is_refused_and_nothing_is_logged(staged, run_pipeline):
    before = value(staged, "SELECT COUNT(*) FROM etl_run_log")
    with pytest.raises(ValueError):
        run_pipeline("not-a-run-id")
    assert value(staged, "SELECT COUNT(*) FROM etl_run_log") == before


# ---------- ETL-04: what lands in the warehouse ----------

def test_etl04e_loaded_sales_match_hand_calculation(staged, run_pipeline):
    run_pipeline(RUN_A)
    q = "SELECT {} FROM fact_sales WHERE run_id = :r"
    assert value(staged, q.format("COUNT(*)"), r=RUN_A) == 5
    assert value(staged, q.format("SUM(total_amount)"), r=RUN_A) == Decimal("413.90")
    assert value(staged, q.format("SUM(quantity)"), r=RUN_A) == 9
    assert value(staged, q.format("COUNT(*) FILTER (WHERE total_amount <> quantity * unit_price)"), r=RUN_A) == 0


def test_etl04f_pos_is_in_store_and_orders_are_online(staged, run_pipeline):
    run_pipeline(RUN_A)
    sql = """SELECT COUNT(*) FROM fact_sales f JOIN dim_channel c ON f.channel_key = c.channel_key
             WHERE f.run_id = :r AND c.channel_code = :ch AND f.source_name = :src"""
    assert value(staged, sql, r=RUN_A, ch="in_store", src="pos_csv") == 3
    assert value(staged, sql, r=RUN_A, ch="online", src="orders_api") == 2


def test_etl04g_feedback_and_inventory_loaded(staged, run_pipeline):
    run_pipeline(RUN_A)
    assert value(staged, "SELECT SUM(rating) FROM fact_feedback WHERE run_id = :r", r=RUN_A) == 7
    assert value(staged, "SELECT SUM(stock_value) FROM fact_inventory WHERE run_id = :r", r=RUN_A) == Decimal("192.00")


def test_etl04h_empty_comment_is_stored_as_null(staged, run_pipeline):
    # Not as the text 'NaN' (happens with pandas 3 - see QA note to David)
    run_pipeline(RUN_A)
    comment = value(staged, "SELECT comment FROM fact_feedback WHERE source_record_id = 'QA-F2'")
    assert comment is None, f"empty comment stored as {comment!r}"


def test_etl03f_every_fact_row_keeps_its_source_and_run(staged, run_pipeline):
    run_pipeline(RUN_A)
    with staged.connect() as conn:
        sales_ids = set(conn.execute(text("SELECT source_record_id FROM fact_sales WHERE run_id = :r"),
                                     {"r": RUN_A}).scalars())
    assert sales_ids == {"QA-S1", "QA-S2", "QA-S3", "QA-O1", "QA-O2"}


# ---------- ETL-05: running again changes nothing ----------

def test_etl05c_running_the_same_run_twice_adds_nothing(staged, run_pipeline):
    run_pipeline(RUN_A)
    before = {t: value(staged, f"SELECT COUNT(*) FROM {t} WHERE run_id = :r", r=RUN_A) for t in FACTS}
    run_pipeline(RUN_A)
    after = {t: value(staged, f"SELECT COUNT(*) FROM {t} WHERE run_id = :r", r=RUN_A) for t in FACTS}
    assert after == before == {"fact_sales": 5, "fact_feedback": 2, "fact_inventory": 2}
    assert all(e["rows_inserted"] == 0 for e in log(staged, RUN_A).values()), "second run inserted rows"
    assert value(staged, "SELECT COUNT(*) FROM etl_run_log WHERE run_id = :r", r=RUN_A) == 4


def test_etl07_a_run_loads_only_its_own_rows(staged, run_pipeline):
    run_pipeline(RUN_B)
    assert value(staged, "SELECT COUNT(*) FROM fact_sales WHERE run_id = :r", r=RUN_B) == 1
    assert value(staged, "SELECT COUNT(*) FROM fact_sales WHERE run_id = :r", r=RUN_A) == 0
