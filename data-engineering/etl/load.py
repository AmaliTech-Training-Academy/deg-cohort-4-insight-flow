"""Load: write transformed rows into the warehouse, safely re-runnable.

Every function takes an open connection, so the caller (pipeline.py) decides the
transaction: if anything fails, everything written in it is rolled back.
Each function returns its counts for etl_run_log.
"""
import logging

import pandas as pd
from sqlalchemy import text

logger = logging.getLogger(__name__)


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


if __name__ == "__main__":
    # Manual check: python -m etl.load [run_id]  (default: the fixture's run 1111...)
    import sys

    from etl.db import warehouse_engine
    from etl.extract import extract_run
    from etl.logging_config import setup_logging
    from etl.transform import build_customers

    setup_logging()
    run = sys.argv[1] if len(sys.argv) > 1 else "11111111-1111-1111-1111-111111111111"
    customers = build_customers(extract_run(run))
    with warehouse_engine().begin() as conn:
        print(upsert_customers(conn, customers))
