"""Card #41 - ETL tests: the worker's hand-off rules (etl/worker.py, process_run).

The backend validates a run, sets it to 'validated' and queues it. The worker must:
    - load and reconcile a 'validated' run, ending 'reconciled'
    - skip (log only) a run that is not 'validated', changing nothing
    - leave a finished run ('reconciled' / 'failed') exactly as it is
    - end the run 'failed' (never crash) when a step raises, with a safe message
    - never overwrite a run an admin closed while a step was running
    - find and process 'validated' runs that never reached it (the recovery sweep)
These tests call process_run directly (no Redis needed). Fixture runs: 1111 starts
'ingested', 2222 is 'reconciled'.
"""
import pytest
from sqlalchemy import text
from sqlalchemy.exc import OperationalError

from etl.db import staging_engine
from etl.pipeline import run_pipeline
from etl import worker
from etl.worker import process_run, sweep_stuck_runs
from tests.etl.conftest import RUN_1, RUN_2, warehouse_value

pytestmark = pytest.mark.etl


def reconcile_ok(run_id: str) -> None:
    """Stand-in for Prince's reconcile_run: always passes."""


def reconcile_fails(run_id: str) -> None:
    """Stand-in for a reconcile_run that finds a mismatch."""
    raise ValueError("pos_csv: raw 343 - rejected 12 != loaded 330")


STEPS_OK = (("loaded", run_pipeline), ("reconciled", reconcile_ok))

CLOSED_BY_ADMIN = "Closed by an admin"


def admin_closes(run_id: str) -> None:
    """What the backend's close_run does: an active run becomes 'failed'."""
    with staging_engine().begin() as conn:
        conn.execute(text("UPDATE staging.pipeline_runs SET status = 'failed', "
                          "error_message = :message, finished_at = now() WHERE run_id = :run_id"),
                     {"message": CLOSED_BY_ADMIN, "run_id": run_id})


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


def test_etl08_a_run_that_is_not_validated_is_skipped(fresh):
    # Run 1111 is still 'ingested' in the fixture: the backend has not validated it.
    assert process_run(RUN_1, STEPS_OK) is False

    assert run_row(RUN_1) == ("ingested", False, None)  # left for the backend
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


def test_etl12_a_run_closed_during_a_step_keeps_the_admin_status(fresh):
    set_run_status(RUN_1, "validated")

    def load_then_admin_closes(run_id: str) -> None:
        run_pipeline(run_id)
        admin_closes(run_id)

    assert process_run(RUN_1, (("loaded", load_then_admin_closes),
                               ("reconciled", reconcile_ok))) is False

    assert run_row(RUN_1) == ("failed", True, CLOSED_BY_ADMIN)  # not 'loaded' / 'reconciled'


def test_etl13_a_failure_after_an_admin_close_keeps_the_admin_message(fresh):
    set_run_status(RUN_1, "validated")

    def admin_closes_then_step_fails(run_id: str) -> None:
        admin_closes(run_id)
        raise ValueError("pos_csv: raw 343 - rejected 12 != loaded 330")

    assert process_run(RUN_1, (("loaded", admin_closes_then_step_fails),)) is False

    assert run_row(RUN_1) == ("failed", True, CLOSED_BY_ADMIN)


def test_etl14_a_database_error_is_stored_as_a_generic_message(fresh):
    set_run_status(RUN_1, "validated")

    def database_down(run_id: str) -> None:
        raise OperationalError("SELECT secret FROM t", {}, Exception("host db.internal:5435"))

    assert process_run(RUN_1, (("loaded", database_down),)) is False

    status, finished, error = run_row(RUN_1)
    assert (status, finished) == ("failed", True)
    assert error == "Warehouse load failed; the worker log has the details"  # no SQL, no host


def test_etl15_the_sweep_processes_a_validated_run_that_was_never_queued(fresh):
    set_run_status(RUN_1, "validated")  # validated, but its id never reached the worker

    assert sweep_stuck_runs(STEPS_OK) == 1

    assert run_row(RUN_1) == ("reconciled", True, None)
    assert warehouse_value("SELECT COUNT(*) FROM fact_sales") == 7


def test_etl16_the_sweep_leaves_runs_that_are_not_validated_alone(fresh):
    before = (run_row(RUN_1), run_row(RUN_2))  # 'ingested' and 'reconciled'

    assert sweep_stuck_runs(STEPS_OK) == 0

    assert (run_row(RUN_1), run_row(RUN_2)) == before
    assert warehouse_value("SELECT COUNT(*) FROM fact_sales") == 0


def test_etl17_the_sweep_survives_staging_being_down(fresh, monkeypatch):
    def staging_down() -> list[str]:
        raise OperationalError("SELECT run_id ...", {}, Exception("connection refused"))

    monkeypatch.setattr(worker, "find_stuck_runs", staging_down)

    assert sweep_stuck_runs(STEPS_OK) == 0  # logged, not raised: the worker keeps running


def test_etl18_a_swept_run_whose_id_comes_out_of_the_queue_later_is_skipped(fresh):
    set_run_status(RUN_1, "validated")
    sweep_stuck_runs(STEPS_OK)

    assert process_run(RUN_1, STEPS_OK) is False  # the late queue message: already done

    assert run_row(RUN_1) == ("reconciled", True, None)
    assert warehouse_value("SELECT COUNT(*) FROM fact_sales") == 7
