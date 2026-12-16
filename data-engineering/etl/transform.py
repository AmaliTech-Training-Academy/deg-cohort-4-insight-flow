"""Transform: turn clean staging rows into warehouse-ready rows.

Clean rows carry business codes (P003, GH-KUM, in_store, customer 4814) and dates.
The warehouse facts need surrogate keys (product_key, region_key, ...) and date_key.
Keys are always looked up BY CODE in the warehouse, never assumed (handoff rule):
after a downgrade/upgrade, P003 is not guaranteed to be product_key 3.
"""
import logging
from datetime import date

import pandas as pd
from sqlalchemy import text

from etl.db import warehouse_engine

logger = logging.getLogger(__name__)

# dimension name -> (table, natural key column, surrogate key column)
DIMENSIONS = {
    "product": ("dim_product", "product_code", "product_key"),
    "region": ("dim_region", "region_code", "region_key"),
    "channel": ("dim_channel", "channel_code", "channel_key"),
    "customer": ("dim_customer", "customer_id", "customer_key"),
}

# Sources that mention a customer, and the column holding the date of that contact.
CUSTOMER_DATE_COLUMNS = {
    "pos_csv": "sale_date",
    "orders_api": "order_date",
    "feedback_csv": "feedback_date",
}

# The two sales sources: which column holds the sale date, and which channel they are.
SALES_SOURCES = {
    "pos_csv": {"date_column": "sale_date", "channel_code": "in_store"},
    "orders_api": {"date_column": "order_date", "channel_code": "online"},
}
# Exactly the fact_sales columns the ETL writes (keys and loaded_at are filled by the warehouse).
FACT_SALES_COLUMNS = [
    "date_key", "product_key", "region_key", "customer_key", "channel_key",
    "quantity", "unit_price", "total_amount",
    "source_name", "source_record_id", "run_id",
]
FACT_FEEDBACK_COLUMNS = [
    "date_key", "product_key", "customer_key", "channel_key", "rating", "comment",
    "source_name", "source_record_id", "run_id",
]
FACT_INVENTORY_COLUMNS = [
    "date_key", "product_key", "region_key", "stock_on_hand", "unit_cost", "stock_value",
    "source_name", "source_record_id", "run_id",
]


def load_key_map(dimension: str) -> dict:
    """Read one dimension from the warehouse as {natural key: surrogate key}."""
    table, code_column, key_column = DIMENSIONS[dimension]
    with warehouse_engine().connect() as conn:
        rows = conn.execute(text(f"SELECT {code_column}, {key_column} FROM {table}")).all()
    return {code: key for code, key in rows}


def load_key_maps() -> dict[str, dict]:
    """All four key maps at once: {"product": {...}, "region": {...}, ...}.

    Call it AFTER upsert_customers, so the customer map holds this run's customers.
    """
    return {dimension: load_key_map(dimension) for dimension in DIMENSIONS}


def stocked_product_codes() -> set[str]:
    """Products that can have stock (is_stocked = true): P001-P004, not Service Pro."""
    with warehouse_engine().connect() as conn:
        return set(conn.execute(text("SELECT product_code FROM dim_product WHERE is_stocked")).scalars())


def to_date_key(value: date) -> int:
    """2026-11-26 -> 20261126 (the dim_date primary key)."""
    return int(value.strftime("%Y%m%d"))


def add_key(df: pd.DataFrame, code_column: str, dimension: str, key_map: dict) -> pd.DataFrame:
    """Add the surrogate key column for one dimension, e.g. product_code -> product_key.

    Clean rows should only hold known codes. If one does not, stop with the
    record ids, rather than load a fact that points nowhere.
    """
    key_column = DIMENSIONS[dimension][2]
    keys = df[code_column].map(key_map)
    unknown = df.loc[keys.isna(), ["source_record_id", code_column]]
    if not unknown.empty:
        raise ValueError(f"Unknown {dimension} for {len(unknown)} row(s): {unknown.to_dict('records')}")
    return df.assign(**{key_column: keys.astype("int64")})


def build_customers(clean: dict[str, pd.DataFrame]) -> pd.DataFrame:
    """One row per customer_id seen in this run, with the earliest date it appears.

    clean is extract_run()'s result. Returns columns customer_id, first_seen_date
    (the rows for dim_customer; the load keeps the earliest date across runs).
    """
    contacts = [
        clean[source][["customer_id", date_column]].rename(columns={date_column: "seen_date"})
        for source, date_column in CUSTOMER_DATE_COLUMNS.items()
        if not clean[source].empty
    ]
    if not contacts:
        return pd.DataFrame(columns=["customer_id", "first_seen_date"])

    customers = (
        pd.concat(contacts)
        .groupby("customer_id", as_index=False)["seen_date"].min()
        .rename(columns={"seen_date": "first_seen_date"})
        .sort_values("customer_id", ignore_index=True)
    )
    logger.info("customers: %d distinct in this run", len(customers))
    return customers


def build_sales(clean: dict[str, pd.DataFrame], key_maps: dict[str, dict]) -> pd.DataFrame:
    """POS and online sales in one shape, with every key fact_sales needs.

    One row per sale line (the fact_sales grain). total_amount = quantity * unit_price,
    exact Decimal arithmetic, so the warehouse CHECK ck_fact_sales_total holds.
    """
    parts = [
        clean[source].assign(
            sale_date=clean[source][info["date_column"]],
            channel_code=info["channel_code"],
        )
        for source, info in SALES_SOURCES.items()
        if not clean[source].empty
    ]
    if not parts:
        return pd.DataFrame(columns=FACT_SALES_COLUMNS)

    sales = pd.concat(parts, ignore_index=True)
    sales["date_key"] = sales["sale_date"].map(to_date_key)
    for code_column, dimension in (("product_code", "product"), ("region_code", "region"),
                                   ("channel_code", "channel"), ("customer_id", "customer")):
        sales = add_key(sales, code_column, dimension, key_maps[dimension])
    sales["total_amount"] = sales["quantity"] * sales["unit_price"]

    logger.info("sales: %d rows (%s)", len(sales), sales["source_name"].value_counts().to_dict())
    return sales[FACT_SALES_COLUMNS]


def build_feedback(clean: dict[str, pd.DataFrame], key_maps: dict[str, dict]) -> pd.DataFrame:
    """Feedback rows with the keys fact_feedback needs (one row per feedback entry).

    The channel comes from the row itself (in_store / online). No region: the source
    has none. An empty comment is valid and is stored as NULL (handoff rule).
    """
    feedback = clean["feedback_csv"]
    if feedback.empty:
        return pd.DataFrame(columns=FACT_FEEDBACK_COLUMNS)

    feedback = feedback.assign(
        date_key=feedback["feedback_date"].map(to_date_key),
        comment=feedback["comment"].map(lambda c: c if isinstance(c, str) and c.strip() else None),
    )
    for code_column, dimension in (("product_code", "product"), ("channel", "channel"),
                                   ("customer_id", "customer")):
        feedback = add_key(feedback, code_column, dimension, key_maps[dimension])

    logger.info("feedback: %d rows", len(feedback))
    return feedback[FACT_FEEDBACK_COLUMNS]


def build_inventory(clean: dict[str, pd.DataFrame], key_maps: dict[str, dict]) -> pd.DataFrame:
    """Weekly stock snapshots with the keys fact_inventory needs.

    Grain: one product, in one region, on one snapshot date.
    stock_value = stock_on_hand * unit_cost (exact Decimal).
    Only stocked products may have inventory (Service Pro P005 never does).
    """
    inventory = clean["inventory_db"]
    if inventory.empty:
        return pd.DataFrame(columns=FACT_INVENTORY_COLUMNS)

    not_stocked = inventory.loc[~inventory["product_code"].isin(stocked_product_codes()),
                                ["source_record_id", "product_code"]]
    if not not_stocked.empty:
        raise ValueError(f"Inventory for a product that is not stocked: {not_stocked.to_dict('records')}")

    inventory = inventory.assign(
        date_key=inventory["snapshot_date"].map(to_date_key),
        stock_value=inventory["stock_on_hand"] * inventory["unit_cost"],
    )
    for code_column, dimension in (("product_code", "product"), ("region_code", "region")):
        inventory = add_key(inventory, code_column, dimension, key_maps[dimension])

    logger.info("inventory: %d rows", len(inventory))
    return inventory[FACT_INVENTORY_COLUMNS]


if __name__ == "__main__":
    # Manual check: python -m etl.transform [run_id]  (default: the fixture's run 1111...)
    import sys

    from etl.extract import extract_run
    from etl.logging_config import setup_logging

    setup_logging()
    run = sys.argv[1] if len(sys.argv) > 1 else "11111111-1111-1111-1111-111111111111"
    clean = extract_run(run)

    # Customers must be in the warehouse before their keys can be looked up.
    from etl.db import warehouse_engine
    from etl.load import upsert_customers

    with warehouse_engine().begin() as conn:
        upsert_customers(conn, build_customers(clean))

    key_maps = load_key_maps()
    for name, build in (("sales", build_sales), ("feedback", build_feedback),
                        ("inventory", build_inventory)):
        rows = build(clean, key_maps)
        print(f"\n{name}: {len(rows)} rows")
        print(rows.drop(columns=["run_id"]).to_string(index=False))
