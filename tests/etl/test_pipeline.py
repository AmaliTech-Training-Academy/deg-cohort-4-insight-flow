"""Card #41 - ETL tests: run_pipeline(run_id) end to end.

Data: tests/etl/fixtures/clean_staging.sql (real good rows from Prince's generator).
Expected values were worked out by hand from the fixture:
    run 1111: 7 sales (4 POS + 3 online) = 847.40, 3 feedback (ratings 4+5+3),
              3 inventory snapshots = 4188.00, 10 distinct customers
    run 2222: 1 sale (S000073)
"""
from decimal import Decimal

import pytest

from etl.pipeline import run_pipeline
from tests.etl.conftest import RUN_1, RUN_2, RUN_BAD, add_staging_rows, warehouse_value

pytestmark = pytest.mark.etl

FACT_TABLES = ("fact_sales", "fact_feedback", "fact_inventory")


def test_etl01_run_loads_every_table_with_the_right_totals(fresh):
    counts = run_pipeline(RUN_1)

    assert counts["dim_customer"] == {"rows_read": 10, "rows_inserted": 10, "rows_updated": 0}
    assert counts["fact_sales"] == {"rows_read": 7, "rows_inserted": 7, "rows_updated": 0}
    assert counts["fact_feedback"] == {"rows_read": 3, "rows_inserted": 3, "rows_updated": 0}
    assert counts["fact_inventory"] == {"rows_read": 3, "rows_inserted": 3, "rows_updated": 0}

    assert warehouse_value("SELECT SUM(total_amount) FROM fact_sales") == Decimal("847.40")
    assert warehouse_value("SELECT SUM(rating) FROM fact_feedback") == 12
    assert warehouse_value("SELECT SUM(stock_value) FROM fact_inventory") == Decimal("4188.00")
    assert warehouse_value("SELECT COUNT(*) FROM dim_customer") == 10


def test_etl02_every_fact_row_carries_its_lineage(fresh):
    run_pipeline(RUN_1)

    for table in FACT_TABLES:
        assert warehouse_value(f"SELECT COUNT(*) FROM {table} WHERE run_id <> :run", run=RUN_1) == 0
    assert warehouse_value(
        "SELECT COUNT(*) FROM fact_sales WHERE source_name = 'orders_api'") == 3
    assert warehouse_value(
        "SELECT comment IS NULL FROM fact_feedback WHERE source_record_id = 'F000189'") is True


def test_etl03_running_the_same_run_again_changes_nothing(fresh):
    run_pipeline(RUN_1)
    rows_before = {t: warehouse_value(f"SELECT COUNT(*) FROM {t}") for t in FACT_TABLES}

    counts = run_pipeline(RUN_1)

    for table in ("dim_customer", *FACT_TABLES):
        assert counts[table]["rows_inserted"] == 0, table
        assert counts[table]["rows_updated"] == 0, table
    assert {t: warehouse_value(f"SELECT COUNT(*) FROM {t}") for t in FACT_TABLES} == rows_before
    assert warehouse_value("SELECT COUNT(*) FROM etl_run_log") == 4  # reset, not duplicated


def test_etl04_a_run_loads_only_its_own_rows(fresh):
    counts = run_pipeline(RUN_2)

    assert counts["fact_sales"]["rows_inserted"] == 1
    assert counts["fact_feedback"]["rows_read"] == 0
    assert counts["fact_inventory"]["rows_read"] == 0
    assert warehouse_value("SELECT source_record_id FROM fact_sales") == "S000073"


def test_etl05_a_failing_fact_rolls_back_every_fact_of_the_run(fresh):
    add_staging_rows(f"""
        INSERT INTO staging.clean_pos_sales (run_id, source_record_id, sale_id, sale_date,
            product_code, region_code, customer_id, quantity, unit_price)
        VALUES ('{RUN_BAD}', 'S000080', 'S000080', '2026-10-03', 'P002', 'GH-ACC', 9288, 3, 35.00);
        INSERT INTO staging.clean_inventory (run_id, source_record_id, snapshot_date,
            product_code, region_code, stock_on_hand, unit_cost)
        VALUES ('{RUN_BAD}', '2026-09-15|P005|GH-ACC', '2026-09-15', 'P005', 'GH-ACC', 10, 60.00);
    """)

    with pytest.raises(ValueError, match="not stocked"):
        run_pipeline(RUN_BAD)

    assert warehouse_value("SELECT COUNT(*) FROM fact_sales") == 0  # the good sale was rolled back
    for table in FACT_TABLES:
        status = warehouse_value(
            "SELECT status FROM etl_run_log WHERE run_id = :run AND target_table = :table",
            run=RUN_BAD, table=table)
        assert status == "failed", table


def test_etl06_a_bad_run_id_is_refused_before_any_database_work(fresh):
    with pytest.raises(ValueError, match="badly formed"):
        run_pipeline("not-a-uuid")

    assert warehouse_value("SELECT COUNT(*) FROM etl_run_log") == 0
