"""ETL worker: waits for run ids on a Redis queue and runs the data steps for each run.

Hand-off (option B, validation in the backend):
    backend : ingest_all -> 'ingested' -> validate_run -> 'validated' -> LPUSH insightflow:etl:runs
    worker  : BRPOP -> run is 'validated'? -> run_pipeline -> 'loaded'
                    -> reconcile_run -> 'reconciled'   (any error -> 'failed' + message)
The worker writes only status, error_message and finished_at of staging.pipeline_runs, and
each update only applies while the run still has the status the worker expects: a run an
admin closes meanwhile keeps the admin's status and message.

Recovery: at start-up and every SWEEP_SECONDS the worker also processes runs still
'validated' in staging.pipeline_runs, so a run whose id was lost (e.g. the worker crashed
after BRPOP) does not stay active and block new runs.

Run it: python -m etl.worker   (stop with Ctrl+C; in Docker, `docker stop` lets the
current run finish first).
"""
import logging
import signal
import time
import uuid

import redis
from sqlalchemy import bindparam, text

from etl import config
from etl.db import staging_engine
from etl.pipeline import run_pipeline

logger = logging.getLogger(__name__)

FINAL_STATUSES = ("reconciled", "failed")  # finished_at is set when a run reaches one of these
_FINAL_SQL = ", ".join(f"'{status}'" for status in FINAL_STATUSES)  # 'reconciled', 'failed'
MAX_ERROR_LENGTH = 1000
QUEUE_WAIT_SECONDS = 5  # BRPOP timeout, so a stop request is noticed within 5 s
SWEEP_SECONDS = 300  # how often to look for 'validated' runs that never reached the queue


def _not_available(name: str, owner: str):
    """Stand-in for a step that is not written yet: the run fails with a clear message."""

    def step(run_id: str) -> None:
        raise NotImplementedError(f"{name} is not available yet ({owner})")

    return step


# Prince's reconciliation step (validate_run runs in the backend, not here).
try:
    from quality import ReconciliationError, reconcile_run  # data-engineering/quality (Prince)
except ImportError:
    reconcile_run = _not_available("reconcile_run", "Prince")


    class ReconciliationError(Exception):
        """Stand-in so SAFE_ERRORS below still works without the quality package."""

# error_message is shown to admins (GET /api/ingestion/runs). Only these errors carry our
# own, safe messages (unknown codes, reconciliation mismatches, a missing step); any other
# error (e.g. a database error with SQL or a hostname) is stored as GENERIC_ERROR.
SAFE_ERRORS = (ValueError, NotImplementedError, ReconciliationError)
GENERIC_ERROR = "Warehouse load failed; the worker log has the details"

# The worker only takes runs the backend has validated.
READY_STATUS = "validated"

# The steps of one run, in order: (status to set after the step, the step itself).
STEPS = (
    ("loaded", run_pipeline),
    ("reconciled", reconcile_run),
)

# The active statuses the worker owns: only these may become 'failed' by the worker.
WORKER_STATUSES = (READY_STATUS, "loaded")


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


def set_status(run_id: str, status: str, expected: tuple[str, ...],
               error_message: str | None = None) -> bool:
    """Set one run's status, but only while it is still one of `expected`.

    Returns False (and changes nothing) if the status changed meanwhile, e.g. an admin
    closed the run. Writes status, error_message and finished_at only.
    """
    with staging_engine().begin() as conn:
        updated = conn.execute(
            text(f"""
                UPDATE {config.STAGING_SCHEMA}.pipeline_runs
                SET status = :status,
                    error_message = :error_message,
                    finished_at = CASE WHEN :status IN ({_FINAL_SQL}) THEN now()
                                       ELSE finished_at END
                WHERE run_id = :run_id AND status IN :expected
                RETURNING run_id
            """).bindparams(bindparam("expected", expanding=True)),
            {"run_id": run_id, "status": status, "error_message": error_message,
             "expected": list(expected)},
        ).first()
    if updated is None:
        return False
    logger.info("run %s: status %s", run_id, status)
    return True


def safe_message(error: Exception) -> str:
    """The error text to store for admins: ours as it is, anything else generic."""
    if isinstance(error, SAFE_ERRORS):
        return f"{type(error).__name__}: {error}"[:MAX_ERROR_LENGTH]
    return GENERIC_ERROR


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
        if current != READY_STATUS:  # not validated yet, or already finished/closed: not ours
            logger.warning("run %s: status is %r, expected %r: skipped", run_id, current,
                           READY_STATUS)
            return False
        previous = READY_STATUS
        for status, step in steps:
            step(run_id)
            if not set_status(run_id, status, expected=(previous,)):
                logger.warning("run %s: status changed before it could become %r "
                               "(closed by an admin?): left as it is", run_id, status)
                return False
            previous = status
    except Exception as error:  # noqa: BLE001 - any failure must end the run as 'failed'
        logger.exception("run %s: failed", run_id)
        try:
            # Only a run the worker still owns: never replace an admin's close.
            if not set_status(run_id, "failed", expected=WORKER_STATUSES,
                              error_message=safe_message(error)):
                logger.warning("run %s: already closed, its status was kept", run_id)
        except Exception:  # noqa: BLE001 - e.g. staging down: log it and keep the worker alive
            logger.exception("run %s: could not record the failure", run_id)
        return False
    return True


def find_stuck_runs() -> list[str]:
    """Run ids still READY_STATUS in staging.pipeline_runs, oldest first."""
    with staging_engine().connect() as conn:
        rows = conn.execute(
            text(f"SELECT run_id FROM {config.STAGING_SCHEMA}.pipeline_runs "
                 "WHERE status = :ready ORDER BY started_at"),
            {"ready": READY_STATUS},
        ).scalars()
        return [str(run_id) for run_id in rows]


def sweep_stuck_runs(steps=STEPS) -> int:
    """Process every run still waiting in READY_STATUS. Returns how many it found.

    Never raises: if staging is not reachable, it logs and tries again at the next sweep.
    A run that is also still in the queue is harmless: when its id comes out of the queue
    it is no longer 'validated', so process_run skips it.
    """
    try:
        run_ids = find_stuck_runs()
    except Exception:  # noqa: BLE001 - e.g. staging down: keep the worker alive
        logger.exception("sweep: could not read %s.pipeline_runs", config.STAGING_SCHEMA)
        return 0
    for run_id in run_ids:
        if _stop_requested:
            break
        logger.warning("sweep: run %s is still %r, processing it", run_id, READY_STATUS)
        process_run(run_id, steps)
    return len(run_ids)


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

    next_sweep = 0.0  # 0 = sweep straight away, at start-up
    while not _stop_requested:
        if time.monotonic() >= next_sweep:
            sweep_stuck_runs()
            next_sweep = time.monotonic() + SWEEP_SECONDS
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
