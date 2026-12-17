"""Inventory source (inventory_db), read from the `inventory` table of its own database.

Reads only: the query runs in a read-only transaction with time limits. Every value is
turned into text by Postgres itself (12.50 stays "12.50"), so the rows are stored exactly
as the source holds them; cleaning and rejecting rows is Prince's validation step.
"""

from sqlalchemy import URL, create_engine, text
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.pool import NullPool

from app.connectors.csv_connector import MAX_ROWS

# The contract's raw_inventory columns, plus the source row's id (its source_record_id).
INVENTORY_FIELDS = ("snapshot_date", "product_code", "region_code", "stock_on_hand", "unit_cost")

CONNECT_TIMEOUT_SECONDS = 10
STATEMENT_TIMEOUT = "30s"

# Fixed text: no part of it comes from a request or from settings.
_QUERY = text(
    "SELECT id::text AS source_record_id, "
    + ", ".join(f"{field}::text AS {field}" for field in INVENTORY_FIELDS)
    + " FROM inventory ORDER BY id LIMIT :limit"
)

RawInventoryRow = dict[str, str | None]


class InventorySourceError(Exception):
    """The inventory database cannot be read; the run that reads it fails."""


def read_inventory(database_url: str | URL, max_rows: int = MAX_ROWS) -> list[RawInventoryRow]:
    """Read every inventory row as raw text, keyed by the contract's columns.

    `database_url` comes from server configuration, or from an address an admin set
    on an allowed host (a URL object, so the password is never turned into text).
    Its driver must be psycopg (postgresql+psycopg://...). The error messages never
    contain the URL.
    """
    engine = create_engine(
        database_url,
        connect_args={"connect_timeout": CONNECT_TIMEOUT_SECONDS},
        poolclass=NullPool,  # one read per run: no connections kept open afterwards
    )
    try:
        with engine.connect() as conn, conn.begin():
            conn.execute(text("SET TRANSACTION READ ONLY"))
            conn.execute(text(f"SET LOCAL statement_timeout = '{STATEMENT_TIMEOUT}'"))
            # One row more than allowed tells us the table is over the limit.
            rows = conn.execute(_QUERY, {"limit": max_rows + 1}).mappings().all()
    except SQLAlchemyError as exc:
        raise InventorySourceError("The inventory database could not be read") from exc
    finally:
        engine.dispose()

    if len(rows) > max_rows:
        raise InventorySourceError(f"The inventory table has more than {max_rows} rows")
    return [dict(row) for row in rows]
