"""Write the ETL run log (warehouse table etl_run_log).

One row per run_id and warehouse table, e.g. (run 7f3e..., fact_sales).
Prince's reconciliation reads these rows, so every load step records:
    start()  -> status 'running'
    finish() -> status 'success' + row counts
    fail()   -> status 'failed'  + error message

Each function commits in its OWN short transaction, so the log survives
even when the load itself fails and is rolled back.
"""
import logging  # NEW

from sqlalchemy import text

from etl.db import warehouse_engine

logger = logging.getLogger(__name__)  # NEW

MAX_ERROR_LENGTH = 1000  # keep the log readable; the full traceback goes to the console


def start(run_id: str, target_table: str) -> None:
    """Mark a table load as running. Re-running the same run_id resets its row."""
    with warehouse_engine().begin() as conn:
        conn.execute(
            text("""
                INSERT INTO etl_run_log (run_id, target_table, status)
                VALUES (:run_id, :target_table, 'running')
                ON CONFLICT (run_id, target_table) DO UPDATE
                SET status = 'running', rows_read = 0, rows_inserted = 0, rows_updated = 0,
                    started_at = now(), finished_at = NULL, error_message = NULL
            """),
            {"run_id": run_id, "target_table": target_table},
        )

    logger.info("run %s %s: started", run_id, target_table)


def finish(run_id: str, target_table: str, rows_read: int, rows_inserted: int,
           rows_updated: int = 0) -> None:
    """Mark a table load as successful and store its row counts."""
    with warehouse_engine().begin() as conn:
        conn.execute(
            text("""
                UPDATE etl_run_log
                SET status = 'success', rows_read = :rows_read, rows_inserted = :rows_inserted,
                    rows_updated = :rows_updated, finished_at = now()
                WHERE run_id = :run_id AND target_table = :target_table
            """),
            {"run_id": run_id, "target_table": target_table, "rows_read": rows_read,
             "rows_inserted": rows_inserted, "rows_updated": rows_updated},
        )

    logger.info("run %s %s: success, read %d, inserted %d, updated %d",
                run_id, target_table, rows_read, rows_inserted, rows_updated)


def fail(run_id: str, target_table: str, error: Exception) -> None:
    """Mark a table load as failed and store why."""
    message = f"{type(error).__name__}: {error}"[:MAX_ERROR_LENGTH]
    with warehouse_engine().begin() as conn:
        conn.execute(
            text("""
                UPDATE etl_run_log
                SET status = 'failed', finished_at = now(), error_message = :message
                WHERE run_id = :run_id AND target_table = :target_table
            """),
            {"run_id": run_id, "target_table": target_table, "message": message},
        )

    logger.error("run %s %s: FAILED, %s", run_id, target_table, message)


if __name__ == "__main__":
    # Manual demo: one successful and one failed table load under a new run_id.
    import uuid

    from etl.logging_config import setup_logging  # NEW

    setup_logging()  # NEW
    demo_run = str(uuid.uuid4())
    start(demo_run, "fact_sales")
    finish(demo_run, "fact_sales", rows_read=3, rows_inserted=3)
    start(demo_run, "fact_feedback")
    fail(demo_run, "fact_feedback", ValueError("demo failure"))
    print("Demo run_id:", demo_run)
