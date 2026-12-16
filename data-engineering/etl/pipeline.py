"""run_pipeline(run_id): load one run's clean staging rows into the warehouse.

Called by the backend's pipeline job after Prince's validate_run (staging contract,
run flow step 4). It never touches staging.pipeline_runs: the caller sets the run
status from what this function returns (success) or raises (failure).

Order of work:
    1. check_warehouse()            migrated and seeded? (fail fast)
    2. extract_run(run_id)          this run's staging.clean_* rows only
    3. dim_customer                 committed on its own: the facts need its keys
    4. fact_sales, fact_feedback,   ONE transaction: all three or none
       fact_inventory
Every table load is recorded in etl_run_log (running -> success / failed).
Safe to run again for the same run_id: the loads are idempotent.
"""
import logging
import uuid

from etl import run_log
from etl.db import check_warehouse, warehouse_engine
from etl.extract import extract_run
from etl.load import upsert_customers, upsert_facts
from etl.transform import (build_customers, build_feedback, build_inventory, build_sales,
                           load_key_maps)

logger = logging.getLogger(__name__)

# Fact table -> the transform that builds its rows (loaded in this order).
FACT_BUILDERS = {
    "fact_sales": build_sales,
    "fact_feedback": build_feedback,
    "fact_inventory": build_inventory,
}


def run_pipeline(run_id: str) -> dict:
    """Load one run into the warehouse. Returns the counts per warehouse table.

    Example: {"dim_customer": {"rows_read": 10, "rows_inserted": 10, "rows_updated": 0},
              "fact_sales": {...}, "fact_feedback": {...}, "fact_inventory": {...}}
    Raises if anything fails; nothing of the failed facts stays in the warehouse.
    """
    run_id = str(uuid.UUID(str(run_id)))  # refuse a bad run id before touching any database
    logger.info("run %s: pipeline started", run_id)
    check_warehouse()
    clean = extract_run(run_id)

    # 1. Customers first, committed on their own (the fact transforms look up their keys).
    run_log.start(run_id, "dim_customer")
    try:
        with warehouse_engine().begin() as conn:
            customer_counts = upsert_customers(conn, build_customers(clean))
    except Exception as error:
        run_log.fail(run_id, "dim_customer", error)
        raise
    run_log.finish(run_id, "dim_customer", **customer_counts)

    # 2. All facts in ONE transaction: if one fails, the others are rolled back too.
    for table in FACT_BUILDERS:
        run_log.start(run_id, table)
    try:
        key_maps = load_key_maps()
        with warehouse_engine().begin() as conn:
            fact_counts = {table: upsert_facts(conn, table, build(clean, key_maps))
                           for table, build in FACT_BUILDERS.items()}
    except Exception as error:
        for table in FACT_BUILDERS:
            run_log.fail(run_id, table, error)
        raise
    # Logged as success only AFTER the commit, so the log never claims rows that were rolled back.
    for table, counts in fact_counts.items():
        run_log.finish(run_id, table, **counts)

    results = {"dim_customer": customer_counts, **fact_counts}
    logger.info("run %s: pipeline finished", run_id)
    return results


if __name__ == "__main__":
    # Manual run: python -m etl.pipeline <run_id>
    import sys

    from etl.logging_config import setup_logging

    setup_logging()
    if len(sys.argv) != 2:
        sys.exit("Usage: python -m etl.pipeline <run_id>")
    for table, counts in run_pipeline(sys.argv[1]).items():
        print(f"{table:15} {counts}")
