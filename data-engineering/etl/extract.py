"""Extract: read one run's clean staging rows (staging contract v1).

The ETL never reads raw files or raw_* tables. Prince's validate_run has already
written the good rows of a run to staging.clean_*; this module reads exactly
those rows, for exactly one run_id, into pandas DataFrames.
"""
import logging

import pandas as pd
from sqlalchemy import text

from etl import config
from etl.db import staging_engine

logger = logging.getLogger(__name__)


def extract_source(source_name: str, run_id: str) -> pd.DataFrame:
    """Return the clean rows of one source for one run (empty if there are none)."""
    if source_name not in config.CLEAN_TABLES:
        raise ValueError(f"Unknown source {source_name!r}, expected one of {config.SOURCES}")

    # Table name from our own config (safe in an f-string); run_id as a bound parameter.
    table = f"{config.STAGING_SCHEMA}.{config.CLEAN_TABLES[source_name]}"
    query = text(f"SELECT * FROM {table} WHERE run_id = :run_id ORDER BY source_record_id")

    with staging_engine().connect() as conn:
        # coerce_float=False keeps money as exact Decimal (49.90), not float (49.9000000001).
        rows = pd.read_sql(query, conn, params={"run_id": run_id}, coerce_float=False)

    logger.info("run %s %s: extracted %d rows from %s", run_id, source_name, len(rows), table)
    return rows


def extract_run(run_id: str) -> dict[str, pd.DataFrame]:
    """Return the clean rows of every source for one run: {source_name: DataFrame}."""
    return {source: extract_source(source, run_id) for source in config.SOURCES}


if __name__ == "__main__":
    # Manual check: python -m etl.extract [run_id]  (default: the fixture's run 1111...)
    import sys

    from etl.logging_config import setup_logging

    setup_logging()
    run = sys.argv[1] if len(sys.argv) > 1 else "11111111-1111-1111-1111-111111111111"
    for source, df in extract_run(run).items():
        print(f"\n{source}: {len(df)} rows")
        if not df.empty:
            print(df.drop(columns=["run_id", "ingested_at"]).to_string(index=False))
