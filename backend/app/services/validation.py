"""Validation and cleaning of one pipeline run (staging contract: validate_run).

Reads the run's raw rows (every value TEXT, exactly as received), checks each row against
the rules below and then:

- writes a valid row, typed and standardised, to its clean_* table;
- writes an invalid row to rejected_records with the rule it broke, a reason and the
  original row unchanged.

The caller owns the transaction and the run's status: validate_run only adds rows to the
session and returns the counts. Ingestion commits them and sets the run to "validated".

A row is checked in column order and stops at its first problem. A row whose ID was
already seen in this run is rejected as "duplicate" (the first copy is kept).

Rules (the `rule` column of rejected_records):
    rejected: missing_value, invalid_number, invalid_date, date_out_of_range,
              unknown_code, out_of_range, duplicate
    fixed:    date_format (dd/mm/yyyy -> ISO), code_format (spaces, case, "in-store")

The reference values below are the staging contract's (page 2). The expected results for
the sample data are in data-generator/expected/ (injected_issues.csv and manifest.json).
"""

import re
import uuid
from collections.abc import Callable
from dataclasses import dataclass
from datetime import date
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation
from typing import Any

from sqlalchemy import insert, select
from sqlalchemy.orm import Session

from app.models import (
    CleanFeedback,
    CleanInventory,
    CleanOnlineOrder,
    CleanPosSale,
    PipelineRun,
    RawFeedback,
    RawInventory,
    RawOnlineOrder,
    RawPosSale,
    RejectedRecord,
)

# --- Reference values (staging contract) ---------------------------------------------
PRODUCT_CODES = {"P001", "P002", "P003", "P004", "P005"}
STOCKED_PRODUCT_CODES = {"P001", "P002", "P003", "P004"}  # P005 Service Pro is a service
REGION_CODES = {"GH-ACC", "GH-KUM", "RW-KGL", "RW-HUY"}
CHANNELS = {"in_store", "online"}
ORDER_STATUSES = {"completed"}  # cancelled orders are out of scope (contract open item)
FIRST_DATE = date(2026, 9, 15)  # the dataset's fixed 90-day window
LAST_DATE = date(2026, 12, 13)
CUSTOMER_IDS = (1000, 9999)
RATINGS = (1, 5)
# Largest values the clean_* columns can store: INTEGER and NUMERIC(10, 2). A bigger value
# is rejected as out_of_range here, instead of making the whole run fail in Postgres.
MAX_INTEGER = 2_147_483_647
MAX_MONEY = Decimal("99999999.99")

_ISO_DATE = re.compile(r"\d{4}-\d{2}-\d{2}")
_DMY_DATE = re.compile(r"(\d{2})/(\d{2})/(\d{4})")
_INTEGER = re.compile(r"[+-]?\d+")
_CENT = Decimal("0.01")


class RowRejected(Exception):
    """The current row breaks a rule: it goes to rejected_records."""

    def __init__(self, rule: str, reason: str) -> None:
        super().__init__(reason)
        self.rule = rule
        self.reason = reason


class RunNotIngestedError(Exception):
    """validate_run only works on a run whose status is "ingested"."""


class _Row:
    """One raw row being checked. Remembers whether a value had to be fixed."""

    def __init__(self, raw: Any) -> None:
        self.raw = raw
        self.fixed = False

    def text(self, column: str) -> str:
        """The value with surrounding spaces removed; missing or empty is rejected."""
        value = getattr(self.raw, column)
        if value is None or value.strip() == "":
            raise RowRejected("missing_value", f"{column} is missing")
        return value.strip()

    def optional_text(self, column: str) -> str | None:
        """The value as received, or None when it is missing or empty."""
        value = getattr(self.raw, column)
        return None if value is None or value.strip() == "" else value

    def code(self, column: str, allowed: set[str]) -> str:
        """Upper-case, trimmed code that must be one of `allowed` (e.g. " p003" -> P003)."""
        raw_value = getattr(self.raw, column)
        value = self.text(column).upper()
        if value not in allowed:
            raise RowRejected("unknown_code", f"{column} {raw_value!r} is not a known code")
        if value != raw_value:
            self.fixed = True  # rule code_format
        return value

    def day(self, column: str) -> date:
        """ISO date, or dd/mm/yyyy converted to ISO; must lie in the dataset's window."""
        value = self.text(column)
        try:
            if _ISO_DATE.fullmatch(value):
                parsed = date.fromisoformat(value)
            elif match := _DMY_DATE.fullmatch(value):
                day_, month, year = (int(part) for part in match.groups())
                parsed = date(year, month, day_)
                self.fixed = True  # rule date_format
            else:
                raise ValueError
        except ValueError:
            raise RowRejected("invalid_date", f"{column} {value!r} is not a date") from None
        if not FIRST_DATE <= parsed <= LAST_DATE:
            raise RowRejected(
                "date_out_of_range",
                f"{column} {parsed} is outside {FIRST_DATE}..{LAST_DATE}",
            )
        if value != getattr(self.raw, column):
            self.fixed = True
        return parsed

    def integer(self, column: str, low: int | None = None, high: int | None = None) -> int:
        value = self.text(column)
        if not _INTEGER.fullmatch(value):
            raise RowRejected("invalid_number", f"{column} {value!r} is not a whole number")
        number = int(value)
        high = MAX_INTEGER if high is None else high
        if (low is not None and number < low) or number > high:
            limits = f"{'' if low is None else low}..{high}"
            raise RowRejected("out_of_range", f"{column} {number} is outside {limits}")
        return number

    def money(self, column: str) -> Decimal:
        """An amount from 0 to MAX_MONEY, rounded to cents."""
        value = self.text(column)
        try:
            amount = Decimal(value)
        except InvalidOperation:
            raise RowRejected("invalid_number", f"{column} {value!r} is not a number") from None
        if not amount.is_finite():
            raise RowRejected("invalid_number", f"{column} {value!r} is not a number")
        if amount < 0:
            raise RowRejected("out_of_range", f"{column} {amount} is negative")
        if amount > MAX_MONEY:
            raise RowRejected("out_of_range", f"{column} {amount} is larger than {MAX_MONEY}")
        return amount.quantize(_CENT, rounding=ROUND_HALF_UP)

    def channel(self, column: str) -> str:
        """in_store or online; "in-store" or "In Store" are standardised."""
        raw_value = getattr(self.raw, column)
        value = re.sub(r"[\s-]+", "_", self.text(column).lower())
        if value not in CHANNELS:
            raise RowRejected("unknown_code", f"{column} {raw_value!r} is not a known channel")
        if value != raw_value:
            self.fixed = True  # rule code_format
        return value


# --- Per-source checks: raw row -> clean values (or RowRejected) ----------------------
def _pos_sale(row: _Row) -> dict[str, Any]:
    return {
        "sale_id": row.text("sale_id"),
        "sale_date": row.day("sale_date"),
        "product_code": row.code("product_code", PRODUCT_CODES),
        "region_code": row.code("region_code", REGION_CODES),
        "customer_id": row.integer("customer_id", *CUSTOMER_IDS),
        "quantity": row.integer("quantity", low=1),
        "unit_price": row.money("unit_price"),
    }


def _online_order(row: _Row) -> dict[str, Any]:
    status = row.text("order_status").lower()
    if status not in ORDER_STATUSES:
        raise RowRejected("unknown_code", f"order_status {status!r} is not a known status")
    return {
        "order_id": row.text("order_id"),
        "order_date": row.day("order_date"),
        "product_code": row.code("product_code", PRODUCT_CODES),
        "region_code": row.code("region_code", REGION_CODES),
        "customer_id": row.integer("customer_id", *CUSTOMER_IDS),
        "quantity": row.integer("quantity", low=1),
        "unit_price": row.money("unit_price"),
        "order_status": status,
    }


def _inventory(row: _Row) -> dict[str, Any]:
    values = {
        "snapshot_date": row.day("snapshot_date"),
        "product_code": row.code("product_code", PRODUCT_CODES),
        "region_code": row.code("region_code", REGION_CODES),
        "stock_on_hand": row.integer("stock_on_hand", low=0),
        "unit_cost": row.money("unit_cost"),
    }
    if values["product_code"] not in STOCKED_PRODUCT_CODES:
        raise RowRejected(
            "unknown_code", f"product_code {values['product_code']} is not a stocked product"
        )
    return values


def _feedback(row: _Row) -> dict[str, Any]:
    return {
        "feedback_id": row.text("feedback_id"),
        "feedback_date": row.day("feedback_date"),
        "customer_id": row.integer("customer_id", *CUSTOMER_IDS),
        "product_code": row.code("product_code", PRODUCT_CODES),
        "rating": row.integer("rating", *RATINGS),
        "channel": row.channel("channel"),
        "comment": row.optional_text("comment"),  # an empty comment is valid: stored as NULL
    }


def _inventory_id(values: dict[str, Any]) -> str:
    return f"{values['snapshot_date']}|{values['product_code']}|{values['region_code']}"


@dataclass(frozen=True)
class _Source:
    raw_table: type
    clean_table: type
    business_columns: tuple[str, ...]
    check: Callable[[_Row], dict[str, Any]]
    record_id: Callable[[dict[str, Any]], str]


SOURCES: dict[str, _Source] = {
    "pos_csv": _Source(
        RawPosSale, CleanPosSale,
        ("sale_id", "sale_date", "product_code", "region_code", "customer_id", "quantity",
         "unit_price"),
        _pos_sale, lambda v: v["sale_id"],
    ),
    "orders_api": _Source(
        RawOnlineOrder, CleanOnlineOrder,
        ("order_id", "order_date", "product_code", "region_code", "customer_id", "quantity",
         "unit_price", "order_status"),
        _online_order, lambda v: v["order_id"],
    ),
    "inventory_db": _Source(
        RawInventory, CleanInventory,
        ("snapshot_date", "product_code", "region_code", "stock_on_hand", "unit_cost"),
        _inventory, _inventory_id,
    ),
    "feedback_csv": _Source(
        RawFeedback, CleanFeedback,
        ("feedback_id", "feedback_date", "customer_id", "product_code", "rating", "channel",
         "comment"),
        _feedback, lambda v: v["feedback_id"],
    ),
}


# --- The step itself ------------------------------------------------------------------
def validate_run(db: Session, run_id: uuid.UUID) -> dict[str, dict[str, int]]:
    """Validate and clean every raw row of an "ingested" run.

    Adds the clean_* and rejected_records rows to the session and returns the counts per
    source, e.g. {"pos_csv": {"raw": 343, "clean": 331, "rejected": 12, "fixed": 6}, ...}
    where raw = clean + rejected, and fixed counts the clean rows that needed a fix.
    Does not commit and does not change the run's status: the caller does both.
    """
    run = db.get(PipelineRun, run_id)
    if run is None or run.status != "ingested":
        status = None if run is None else run.status
        raise RunNotIngestedError(f"Run {run_id} is not ingested (status: {status})")

    return {
        source_name: _validate_source(db, run_id, source_name, source)
        for source_name, source in SOURCES.items()
    }


def _validate_source(
    db: Session, run_id: uuid.UUID, source_name: str, source: _Source
) -> dict[str, int]:
    raw_rows = db.scalars(
        select(source.raw_table)
        .where(source.raw_table.run_id == run_id)
        .order_by(source.raw_table.id)  # the order rows arrived in: first copy wins
    ).all()

    clean, rejected, seen = [], [], set()
    fixed = 0
    for raw in raw_rows:
        row = _Row(raw)
        try:
            values = source.check(row)
            record_id = source.record_id(values)
            if record_id in seen:
                raise RowRejected("duplicate", f"{record_id} already appeared in this run")
        except RowRejected as problem:
            rejected.append({
                "run_id": run_id,
                "source_name": source_name,
                "source_record_id": raw.source_record_id,
                "rule": problem.rule,
                "reason": problem.reason,
                "raw_payload": {column: getattr(raw, column) for column in source.business_columns},
            })
            continue
        seen.add(record_id)
        fixed += row.fixed
        clean.append({
            **values,
            "run_id": run_id,
            "source_name": source_name,
            # the ID exactly as ingestion stored it, so reconciliation can match raw to clean
            "source_record_id": raw.source_record_id if raw.source_record_id is not None
            else record_id,
        })

    if clean:
        db.execute(insert(source.clean_table), clean)
    if rejected:
        db.execute(insert(RejectedRecord), rejected)
    return {"raw": len(raw_rows), "clean": len(clean), "rejected": len(rejected), "fixed": fixed}