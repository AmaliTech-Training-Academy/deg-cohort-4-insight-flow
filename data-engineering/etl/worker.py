"""ETL worker: waits for run ids on a Redis queue and runs the data steps for each run.

Hand-off (option B, validation in the backend):
    backend : ingest_all -> 'ingested' -> validate_run -> 'validated' -> LPUSH insightflow:etl:runs
    worker  : BRPOP -> run is 'validated'? -> run_pipeline -> 'loaded'
                    -> reconcile_run -> 'reconciled'   (any error -> 'failed' + message)
The worker writes only status, error_message and finished_at of staging.pipeline_runs.

Run it: python -m etl.worker   (stop with Ctrl+C; in Docker, `docker stop` lets the
current run finish first).
"""
import logging
import signal
import time
import uuid

import redis
from sqlalchemy import text

from etl import config
from etl.db import staging_engine
from etl.pipeline import run_pipeline

logger = logging.getLogger(__name__)

FINAL_STATUSES = ("reconciled", "failed")  # finished_at is set when a run reaches one of these
_FINAL_SQL = ", ".join(f"'{status}'" for status in FINAL_STATUSES)  # 'reconciled', 'failed'
MAX_ERROR_LENGTH = 1000
QUEUE_WAIT_SECONDS = 5  # BRPOP timeout, so a stop request is noticed within 5 s


def _not_available(name: str, owner: str):
    """Stand-in for a step that is not written yet: the run fails with a clear message."""

    def step(run_id: str) -> None:
        raise NotImplementedError(f"{name} is not available yet ({owner})")

    return step


# Prince's reconciliation step (validate_run runs in the backend, not here).
try:
    from quality import reconcile_run  # data-engineering/quality (Prince)
except ImportError:
    reconcile_run = _not_available("reconcile_run", "Prince")

# The worker only takes runs the backend has validated.
READY_STATUS = "validated"

# The steps of one run, in order: (status to set after the step, the step itself).
STEPS = (
    ("loaded", run_pipeline),
    ("reconciled", reconcile_run),
)


class RunNotReadyError(Exception):
    """The run is still active but not in READY_STATUS (e.g. not validated yet)."""


def get_status(run_id: str) -> str:
    """Read one run's status from staging.pipeline_runs (LookupError if it is not there)."""
    with staging_engine().connect() as conn:
        status = conn.execute(
            text(f"SELECT status FROM {config.STAGING_SCHEMA}.pipeline_runs "
                 "WHERE run_id = :run_id"),
            {"run_id": run_id},
        ).scalar_one_or_none()
    if status is None:
        raise LookupError(f"run {run_id} not found in {config.STAGING_SCHEMA}.pipeline_runs")
    return status


def set_status(run_id: str, status: str, error_message: str | None = None) -> None:
    """Update one run in staging.pipeline_runs (status, error_message, finished_at only)."""
    with staging_engine().begin() as conn:
        updated = conn.execute(
            text(f"""
                UPDATE {config.STAGING_SCHEMA}.pipeline_runs
                SET status = :status,
                    error_message = :error_message,
                    finished_at = CASE WHEN :status IN ({_FINAL_SQL}) THEN now()
                                       ELSE finished_at END
                WHERE run_id = :run_id
                RETURNING run_id
            """),
            {"run_id": run_id, "status": status, "error_message": error_message},
        ).first()
    if updated is None:
        raise LookupError(f"run {run_id} not found in {config.STAGING_SCHEMA}.pipeline_runs")
    logger.info("run %s: status %s", run_id, status)


def process_run(run_id: str, steps=STEPS) -> bool:
    """Run every step for one run and record its status. Returns True if it succeeded.

    Never raises: a failure is logged and stored as status 'failed', so the worker
    keeps serving the queue and the run releases the backend's one-active-run lock.
    """
    try:
        run_id = str(uuid.UUID(run_id))
    except ValueError:
        logger.error("ignored queue message %r: not a run id", run_id)
        return False

    logger.info("run %s: received", run_id)
    try:
        current = get_status(run_id)
        if current in FINAL_STATUSES:  # e.g. closed by an admin: never overwrite a final status
            logger.warning("run %s: already %s, nothing to do", run_id, current)
            return False
        if current != READY_STATUS:
            raise RunNotReadyError(f"run is {current!r}, expected {READY_STATUS!r} "
                                   "(validation runs in the backend before the hand-off)")
        for status, step in steps:
            step(run_id)
            set_status(run_id, status)
    except Exception as error:  # noqa: BLE001 - any failure must end the run as 'failed'
        logger.exception("run %s: failed", run_id)
        message = f"{type(error).__name__}: {error}"[:MAX_ERROR_LENGTH]
        try:
            set_status(run_id, "failed", message)
        except Exception:  # noqa: BLE001 - e.g. staging down: log it and keep the worker alive
            logger.exception("run %s: could not record the failure", run_id)
        return False
    return True


_stop_requested = False


def _request_stop(signum, frame) -> None:
    """Signal handler (docker stop sends SIGTERM): finish the current run, then exit."""
    global _stop_requested
    _stop_requested = True
    logger.info("stop requested: finishing the current run, then exiting")


def main() -> None:
    """Serve the queue until stopped."""
    signal.signal(signal.SIGTERM, _request_stop)
    # The socket must wait longer than BRPOP itself, or every quiet wait ends in a timeout error.
    client = redis.Redis.from_url(config.REDIS_URL, socket_timeout=QUEUE_WAIT_SECONDS + 5)
    client.ping()  # fail fast at start if Redis is not reachable
    logger.info("worker started: waiting on %s", config.ETL_QUEUE)

    while not _stop_requested:
        try:
            message = client.brpop([config.ETL_QUEUE], timeout=QUEUE_WAIT_SECONDS)
        except (redis.exceptions.ConnectionError, redis.exceptions.TimeoutError):
            # Redis restarted or the network dropped: wait, then try again.
            logger.warning("Redis not reachable, retrying in %d s", QUEUE_WAIT_SECONDS)
            time.sleep(QUEUE_WAIT_SECONDS)
            continue
        if message is None:
            continue  # nothing queued: check for a stop request, then wait again
        _queue, raw_run_id = message
        process_run(raw_run_id.decode())

    logger.info("worker stopped")


if __name__ == "__main__":
    from etl.logging_config import setup_logging

    setup_logging()
    try:
        main()
    except KeyboardInterrupt:
        logger.info("worker stopped (Ctrl+C)")
