"""reconcile_run: the last step of a run, on the local staging stand-in and warehouse.

Each test loads run 1111 with David's run_pipeline, then checks that reconcile_run
passes when everything adds up and fails, with a clear message, when one thing is off.
Skipped when the local databases are not reachable (same setup as tests/etl).
"""
import pytest
from etl.db import staging_engine, warehouse_engine
from etl.pipeline import run_pipeline
from etl.worker import process_run
from quality import ReconciliationError, reconcile_run
from quality import reconcile as reconcile_module
from sqlalchemy import create_engine

from tests.quality.conftest import RUN_1, run_sql, run_value

pytestmark = pytest.mark.etl


def assert_safe_for_admins(message: str) -> None:
    """The worker shows the message to admins: no SQL, no host names."""
    for word in ("SELECT", "FROM ", "WHERE", "localhost", "postgresql", "5432", "5433"):
        assert word not in message


def test_a_loaded_run_reconciles(staging):
    run_pipeline(RUN_1)

    assert reconcile_run(RUN_1) is None


@pytest.mark.parametrize(("change", "expected"), [
    ("DELETE FROM fact_sales WHERE source_record_id = 'S000067'",
     "POS sales: 4 clean rows but 3 in the warehouse"),
    (("UPDATE fact_sales SET unit_price = 1, total_amount = quantity "
     "WHERE source_record_id = 'O000003'"),
     "Online orders: revenue is"),
    (("UPDATE fact_inventory SET stock_on_hand = stock_on_hand + 1, "
     "stock_value = (stock_on_hand + 1) * unit_cost WHERE source_record_id LIKE '2026-09-15|P001|GH-ACC'"),
     "Inventory: stock value is"),
    ("UPDATE fact_feedback SET rating = 1 WHERE source_record_id = 'F000103'",
     "Feedback: rating total is"),
    ("UPDATE etl_run_log SET status = 'failed' WHERE target_table = 'fact_feedback'",
     "the load of fact_feedback is failed"),
])
def test_a_difference_in_the_warehouse_fails_the_run(staging, change, expected):
    run_pipeline(RUN_1)
    run_sql(warehouse_engine(), change)

    with pytest.raises(ReconciliationError, match=expected) as error:
        reconcile_run(RUN_1)
    assert_safe_for_admins(str(error.value))


def test_a_lost_rejected_row_fails_the_run(staging):
    run_pipeline(RUN_1)
    run_sql(staging_engine(), "DELETE FROM staging.rejected_records WHERE run_id = :run",
            run=RUN_1)

    with pytest.raises(ReconciliationError,
                       match="POS sales: 5 rows received but 4 clean \\+ 0 rejected"):
        reconcile_run(RUN_1)


def test_a_run_that_was_not_loaded_fails(staging):
    with pytest.raises(ReconciliationError, match="the load of fact_sales is missing"):
        reconcile_run(RUN_1)


def test_every_difference_is_listed(staging):
    run_pipeline(RUN_1)
    run_sql(warehouse_engine(), "DELETE FROM fact_sales")

    with pytest.raises(ReconciliationError) as error:
        reconcile_run(RUN_1)
    assert "POS sales" in str(error.value) and "Online orders" in str(error.value)


def test_a_bad_run_id_is_refused(staging):
    with pytest.raises(ReconciliationError, match="not a valid run id"):
        reconcile_run("not-a-uuid")


def test_a_database_problem_gives_a_safe_message(staging, monkeypatch):
    unreachable = create_engine("postgresql+psycopg2://nobody@localhost:1/warehouse")
    monkeypatch.setattr(reconcile_module, "warehouse_engine", lambda: unreachable)

    with pytest.raises(ReconciliationError, match="Could not read") as error:
        reconcile_run(RUN_1)
    assert_safe_for_admins(str(error.value))


def test_the_worker_marks_a_matching_run_reconciled(staging):
    steps = (("loaded", run_pipeline), ("reconciled", reconcile_run))  # validation: backend

    assert process_run(RUN_1, steps) is True
    assert run_value("SELECT status FROM staging.pipeline_runs WHERE run_id = :run",
                     run=RUN_1) == "reconciled"


def test_the_worker_marks_a_mismatch_failed_with_the_message(staging):
    def load_then_lose_a_sale(run_id):
        run_pipeline(run_id)
        run_sql(warehouse_engine(), "DELETE FROM fact_sales WHERE source_record_id = 'S000067'")

    steps = (("loaded", load_then_lose_a_sale), ("reconciled", reconcile_run))

    assert process_run(RUN_1, steps) is False
    assert run_value("SELECT status FROM staging.pipeline_runs WHERE run_id = :run",
                     run=RUN_1) == "failed"
    message = run_value("SELECT error_message FROM staging.pipeline_runs WHERE run_id = :run",
                        run=RUN_1)
    assert message.startswith("ReconciliationError: Totals do not match: POS sales")