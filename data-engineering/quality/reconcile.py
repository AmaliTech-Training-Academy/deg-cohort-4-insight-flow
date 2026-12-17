"""reconcile_run(run_id): the last step of a run, "do the totals add up?".

Run flow (staging contract): ingested -> validated -> loaded -> reconcile_run -> reconciled.
The ETL worker (etl/worker.py) calls it after run_pipeline has loaded the warehouse.

For each source of the run it checks:
    rows    raw = clean + rejected          validation lost no row
            clean = loaded into the warehouse  the load lost no row
    totals  clean = warehouse               revenue and units, stock value, ratings
and that every table of the run's etl_run_log finished with 'success'.

Returns None when everything adds up (the worker then sets 'reconciled').
Raises ReconciliationError when it does not (the worker sets 'failed' and shows the
message to admins): the message lists every difference in plain words, with no SQL or
host names. The technical details go to the worker's log only.

The warehouse rows of a run are found by run_id and source_name: run_pipeline stamps
every fact it delivers with the run's id.
"""
import logging
import uuid

from etl import config
from etl.db import staging_engine, warehouse_engine
from sqlalchemy import text
from sqlalchemy.engine import Connection
from sqlalchemy.exc import SQLAlchemyError

logger = logging.getLogger(__name__)


class ReconciliationError(Exception):
    """The run's warehouse data does not match its sources (message safe to show admins)."""


# One entry per source (staging contract): where its rows are, and which totals to compare.
# totals: {label: (SQL expression over the clean table, SQL expression over the fact table)}
SOURCES = {
    "pos_csv": {
        "label": "POS sales",
        "raw": "raw_pos_sales", "clean": "clean_pos_sales", "fact": "fact_sales",
        "totals": {"revenue": ("SUM(quantity * unit_price)", "SUM(total_amount)"),
                   "units sold": ("SUM(quantity)", "SUM(quantity)")},
    },
    "orders_api": {
        "label": "Online orders",
        "raw": "raw_online_orders", "clean": "clean_online_orders", "fact": "fact_sales",
        "totals": {"revenue": ("SUM(quantity * unit_price)", "SUM(total_amount)"),
                   "units sold": ("SUM(quantity)", "SUM(quantity)")},
    },
    "inventory_db": {
        "label": "Inventory",
        "raw": "raw_inventory", "clean": "clean_inventory", "fact": "fact_inventory",
        "totals": {"stock value": ("SUM(stock_on_hand * unit_cost)", "SUM(stock_value)"),
                   "stock units": ("SUM(stock_on_hand)", "SUM(stock_on_hand)")},
    },
    "feedback_csv": {
        "label": "Feedback",
        "raw": "raw_feedback", "clean": "clean_feedback", "fact": "fact_feedback",
        "totals": {"rating total": ("SUM(rating)", "SUM(rating)")},
    },
}
LOGGED_TABLES = ("dim_customer", "fact_sales", "fact_feedback", "fact_inventory")


def reconcile_run(run_id: str) -> None:
    """Check that the run's warehouse data matches its sources. Raises ReconciliationError."""
    try:
        run_id = str(uuid.UUID(str(run_id)))
    except ValueError:
        raise ReconciliationError(f"{run_id!r} is not a valid run id") from None

    try:
        with staging_engine().connect() as staging, warehouse_engine().connect() as warehouse:
            report = _compare(staging, warehouse, run_id)
    except SQLAlchemyError:
        logger.exception("run %s: reconciliation could not read the databases", run_id)
        raise ReconciliationError(
            "Could not read the staging or warehouse database to check the totals"
        ) from None

    problems = report.pop("problems")
    if problems:
        logger.error("run %s: reconciliation failed: %s", run_id, "; ".join(problems))
        raise ReconciliationError("Totals do not match: " + "; ".join(problems))
    logger.info("run %s: reconciled %s", run_id, report)


def _compare(staging: Connection, warehouse: Connection, run_id: str) -> dict:
    """Count and sum every source in staging and in the warehouse. Lists every difference."""
    schema = config.STAGING_SCHEMA
    report: dict = {}
    problems: list[str] = []

    for source_name, source in SOURCES.items():
        params = {"run": run_id, "source": source_name}
        label = source["label"]

        def staging_value(sql: str, p=params):
            return staging.execute(text(sql), p).scalar() or 0

        def warehouse_value(sql: str, p=params):
            return warehouse.execute(text(sql), p).scalar() or 0

        clean_rows = f"{schema}.{source['clean']} WHERE run_id = :run"
        fact_rows = f"{source['fact']} WHERE run_id = :run AND source_name = :source"
        raw = staging_value(f"SELECT COUNT(*) FROM {schema}.{source['raw']} WHERE run_id = :run")
        rejected = staging_value(f"SELECT COUNT(*) FROM {schema}.rejected_records "
                                 "WHERE run_id = :run AND source_name = :source")
        clean = staging_value(f"SELECT COUNT(*) FROM {clean_rows}")
        loaded = warehouse_value(f"SELECT COUNT(*) FROM {fact_rows}")
        report[source_name] = {"raw": raw, "rejected": rejected, "clean": clean,
                               "loaded": loaded}

        if raw != clean + rejected:
            problems.append(f"{label}: {raw} rows received but {clean} clean + "
                            f"{rejected} rejected")
        if clean != loaded:
            problems.append(f"{label}: {clean} clean rows but {loaded} in the warehouse")
        for total, (clean_sql, fact_sql) in source["totals"].items():
            in_staging = staging_value(f"SELECT {clean_sql} FROM {clean_rows}")
            in_warehouse = warehouse_value(f"SELECT {fact_sql} FROM {fact_rows}")
            report[source_name][total] = in_warehouse
            if in_staging != in_warehouse:
                problems.append(f"{label}: {total} is {in_staging} in the clean data but "
                                f"{in_warehouse} in the warehouse")

    log = dict(warehouse.execute(
        text("SELECT target_table, status FROM etl_run_log WHERE run_id = :run"), {"run": run_id}
    ).all())
    for table in LOGGED_TABLES:
        if log.get(table) != "success":
            problems.append(f"the load of {table} is {log.get(table) or 'missing'}, "
                            "not success")

    report["problems"] = problems
    return report