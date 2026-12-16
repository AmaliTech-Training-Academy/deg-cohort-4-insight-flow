"""Hand-off to the ETL worker: queue an ingested run's id in Redis.

The worker (data-engineering) waits on the list with BRPOP, then validates, loads and
reconciles the run. Only the run id is queued, never data or secrets. The run's status
in staging.pipeline_runs stays the truth: a run whose id could not be queued is still
"ingested" there, so it is not lost.
"""

import logging
import uuid

import redis

from app.core.config import get_settings

logger = logging.getLogger(__name__)

# Agreed with the ETL worker: the backend LPUSHes, the worker BRPOPs (oldest first).
ETL_QUEUE = "insightflow:etl:runs"
TIMEOUT_SECONDS = 5


def enqueue_run(run_id: uuid.UUID) -> bool:
    """LPUSH the run id for the ETL worker. Returns False, and logs why, if it was not queued.

    Never raises: the run is already saved as "ingested", so a Redis problem must not
    turn it into a failure. The log names the error type only, never the Redis URL.
    """
    redis_url = get_settings().redis_url
    if redis_url is None:
        logger.warning("REDIS_URL is not set: run %s was not queued for the ETL worker", run_id)
        return False
    client = redis.Redis.from_url(
        redis_url.get_secret_value(),
        socket_connect_timeout=TIMEOUT_SECONDS,
        socket_timeout=TIMEOUT_SECONDS,
    )
    try:
        client.lpush(ETL_QUEUE, str(run_id))
    except redis.RedisError as exc:
        logger.error(
            "Could not queue run %s for the ETL worker (%s); it stays ingested",
            run_id,
            type(exc).__name__,
        )
        return False
    finally:
        client.close()
    logger.info("Run %s queued for the ETL worker", run_id)
    return True
