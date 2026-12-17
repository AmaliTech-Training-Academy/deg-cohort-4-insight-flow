"""Card #41 - ETL tests: the worker's hand-off rules (etl/worker.py, process_run).

The backend validates a run, sets it to 'validated' and queues it. The worker must:
    - load and reconcile a 'validated' run, ending 'reconciled'
    - refuse a run that is still active but not validated, ending 'failed' with a reason
    - leave a finished run ('reconciled' / 'failed') exactly as it is
    - end the run 'failed' (never crash) when a step raises
These tests call process_run directly (no Redis needed). Fixture runs: 1111 starts
'ingested', 2222 is 'reconciled'.
"""
import pytest
from sqlalchemy import text

from etl.db import staging_engine
from etl.pipeline import run_pipeline
from etl.worker import process_run
from tests.etl.conftest import RUN_1, RUN_2, warehouse_value

pytestmark = pytest.mark.etl


def reconcile_ok(run_id: str) -> None:
    """Stand-in for Prince's reconcile_run: always passes."""


def reconcile_fails(run_id: str) -> None:
    """Stand-in for a reconcile_run that finds a mismatch."""
    raise ValueError("pos_csv: raw 343 - rejected 12 != loaded 330")


STEPS_OK = (("loaded", run_pipeline), ("reconciled", reconcile_ok))


def set_run_status(run_id: str, status: str) -> None:
    with staging_engine().begin() as conn:
        conn.execute(text("UPDATE staging.pipeline_runs SET status = :status, finished_at = NULL, "
                          "error_message = NULL WHERE run_id = :run_id"),
                     {"status": status, "run_id": run_id})


def run_row(run_id: str):
    """(status, finished, error_message) of one run."""
    with staging_engine().connect() as conn:
        return conn.execute(text("SELECT status, finished_at IS NOT NULL, error_message "
                                 "FROM staging.pipeline_runs WHERE run_id = :run_id"),
                            {"run_id": run_id}).one()


def test_etl07_a_validated_run_is_loaded_and_reconciled(fresh):
    set_run_status(RUN_1, "validated")

    assert process_run(RUN_1, STEPS_OK) is True

    assert run_row(RUN_1) == ("reconciled", True, None)
    assert warehouse_value("SELECT COUNT(*) FROM fact_sales") == 7


def test_etl08_a_run_that_is_not_validated_is_refused(fresh):
    # Run 1111 is still 'ingested' in the fixture: the backend has not validated it.
    assert process_run(RUN_1, STEPS_OK) is False

    status, finished, error = run_row(RUN_1)
    assert (status, finished) == ("failed", True)
    assert "expected 'validated'" in error
    assert warehouse_value("SELECT COUNT(*) FROM fact_sales") == 0  # nothing loaded


def test_etl09_a_finished_run_is_left_alone(fresh):
    before = run_row(RUN_2)  # 'reconciled' in the fixture

    assert process_run(RUN_2, STEPS_OK) is False

    assert run_row(RUN_2) == before


def test_etl10_a_failing_step_ends_the_run_as_failed(fresh):
    set_run_status(RUN_1, "validated")

    assert process_run(RUN_1, (("loaded", run_pipeline), ("reconciled", reconcile_fails))) is False

    status, finished, error = run_row(RUN_1)
    assert (status, finished) == ("failed", True)
    assert error.startswith("ValueError: pos_csv: raw 343")


def test_etl11_a_queue_message_that_is_not_a_run_id_is_ignored(fresh):
    assert process_run("not-a-run-id", STEPS_OK) is False

    assert run_row(RUN_1)[0] == "ingested"  # nothing changed
