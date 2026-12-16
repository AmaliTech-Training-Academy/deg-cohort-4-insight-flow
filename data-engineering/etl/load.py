"""Load: write transformed rows into the warehouse, safely re-runnable.

Every function takes an open connection, so the caller (pipeline.py) decides the
transaction: if anything fails, everything written in it is rolled back.
Each function returns its counts for etl_run_log.
"""
import logging

import pandas as pd
from sqlalchemy import text

logger = logging.getLogger(__name__)

# Each fact's natural key: the columns that identify "the same fact" again (handoff
# "upsert targets", each backed by a UNIQUE constraint from migration 002).
FACT_CONFLICT_COLUMNS = {
    "fact_sales": ("source_name", "source_record_id"),
    "fact_feedback": ("source_name", "source_record_id"),
    "fact_inventory": ("date_key", "product_key", "region_key"),
}


def upsert_customers(conn, customers: pd.DataFrame) -> dict:
    """Insert new customers into dim_customer; keep the EARLIEST first_seen_date.

    Re-runnable: a customer already in the warehouse is not duplicated (UNIQUE customer_id).
    Its first_seen_date only changes if this run saw the customer earlier.
    Returns {"rows_read", "rows_inserted", "rows_updated"} for etl_run_log.
    """
    counts = {"rows_read": len(customers), "rows_inserted": 0, "rows_updated": 0}
    upsert = text("""
        INSERT INTO dim_customer (customer_id, first_seen_date)
        VALUES (:customer_id, :first_seen_date)
        ON CONFLICT (customer_id) DO UPDATE
        SET first_seen_date = EXCLUDED.first_seen_date
        WHERE EXCLUDED.first_seen_date < dim_customer.first_seen_date
        RETURNING (xmax = 0) AS inserted
    """)
    for row in customers.to_dict("records"):
        result = conn.execute(upsert, row).scalar()  # None = already there, nothing changed
        if result is True:
            counts["rows_inserted"] += 1
        elif result is False:
            counts["rows_updated"] += 1

    logger.info("dim_customer: read %(rows_read)d, inserted %(rows_inserted)d, "
                "updated %(rows_updated)d", counts)
    return counts


def upsert_facts(conn, table: str, rows: pd.DataFrame) -> dict:
    """Insert fact rows; a fact that is already there is updated only if it changed.

    "Changed" includes run_id: a later run that delivers the same record re-stamps it,
    so counting a fact table WHERE run_id = :run_id gives what that run delivered.
    Re-running the SAME run changes nothing (0 inserted, 0 updated): idempotent.
    Returns {"rows_read", "rows_inserted", "rows_updated"} for etl_run_log.
    """
    counts = {"rows_read": len(rows), "rows_inserted": 0, "rows_updated": 0}
    if rows.empty:
        return counts

    # Column names come from transform's FACT_*_COLUMNS lists, never from user input.
    conflict = FACT_CONFLICT_COLUMNS[table]
    columns = list(rows.columns)
    changeable = [c for c in columns if c not in conflict]
    upsert = text(f"""
        INSERT INTO {table} ({", ".join(columns)})
        VALUES ({", ".join(":" + c for c in columns)})
        ON CONFLICT ({", ".join(conflict)}) DO UPDATE
        SET {", ".join(f"{c} = EXCLUDED.{c}" for c in changeable)}, loaded_at = now()
        WHERE ({", ".join(f"{table}.{c}" for c in changeable)})
              IS DISTINCT FROM ({", ".join(f"EXCLUDED.{c}" for c in changeable)})
        RETURNING (xmax = 0) AS inserted
    """)
    for row in rows.to_dict("records"):
        result = conn.execute(upsert, row).scalar()  # None = same fact, unchanged
        if result is True:
            counts["rows_inserted"] += 1
        elif result is False:
            counts["rows_updated"] += 1

    logger.info("%s: read %d, inserted %d, updated %d", table,
                counts["rows_read"], counts["rows_inserted"], counts["rows_updated"])
    return counts


if __name__ == "__main__":
    # Manual check: python -m etl.load [run_id]  (default: the fixture's run 1111...)
    import sys

    from etl.db import warehouse_engine
    from etl.extract import extract_run
    from etl.logging_config import setup_logging
    from etl.transform import (build_customers, build_feedback, build_inventory, build_sales,
                               load_key_maps)

    setup_logging()
    run = sys.argv[1] if len(sys.argv) > 1 else "11111111-1111-1111-1111-111111111111"
    clean = extract_run(run)
    with warehouse_engine().begin() as conn:
        print(upsert_customers(conn, build_customers(clean)))
    key_maps = load_key_maps()
    with warehouse_engine().begin() as conn:
        for table, build in (("fact_sales", build_sales), ("fact_feedback", build_feedback),
                             ("fact_inventory", build_inventory)):
            print(table, upsert_facts(conn, table, build(clean, key_maps)))
