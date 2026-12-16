"""validate_run: raw rows -> clean_* tables + rejected_records (staging contract).

The full-sample tests load the data generator's files into the raw tables, the same way
ingestion stores them (every value as text), and compare the result with the generator's
answer keys: expected/injected_issues.csv and expected/manifest.json.
"""

import csv
import json
import re
import uuid
from collections import Counter
from collections.abc import Callable
from datetime import date
from decimal import Decimal
from pathlib import Path

import pytest
from sqlalchemy import func, insert, select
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
    User,
    UserRole,
)
from app.services.validation import RunNotIngestedError, validate_run

GENERATOR = Path(__file__).resolve().parents[2] / "data-generator"
needs_sample = pytest.mark.skipif(
    not GENERATOR.is_dir(), reason="data-generator/ is not available (e.g. inside the container)"
)


# --- Helpers ----------------------------------------------------------------------------
@pytest.fixture
def run(db: Session, make_user: Callable[..., User]) -> PipelineRun:
    admin = make_user(email="admin@amalitech.com", role=UserRole.ADMIN)
    run = PipelineRun(triggered_by=admin.id, status="ingested")
    db.add(run)
    db.commit()
    return run


def as_text(value: object) -> str | None:
    """Ingestion stores every value as text; a missing value stays None."""
    return None if value is None else str(value)


def add_raw(db: Session, table: type, run_id: uuid.UUID, rows: list[dict], id_of) -> None:
    db.execute(
        insert(table),
        [{**{k: as_text(v) for k, v in row.items()}, "run_id": run_id,
          "source_record_id": id_of(row)} for row in rows],
    )
    db.commit()


def inventory_seed_rows() -> list[dict]:
    """The rows of source_db/02-seed-inventory.sql, as the database connector reads them."""
    columns = ("snapshot_date", "product_code", "region_code", "stock_on_hand", "unit_cost")
    rows = []
    for line in (GENERATOR / "source_db" / "02-seed-inventory.sql").read_text().splitlines():
        if line.startswith("("):
            values = re.findall(r"'([^']*)'|(-?[\d.]+)|(NULL)", line)
            rows.append({c: (q or n or None) for c, (q, n, _) in zip(columns, values, strict=True)})
    return rows


def inventory_id(row: dict) -> str:
    return f"{row['snapshot_date']}|{row['product_code']}|{row['region_code']}"


def load_sample(db: Session, run_id: uuid.UUID) -> None:
    files = GENERATOR / "files"
    with (files / "pos_sales.csv").open(newline="", encoding="utf-8") as f:
        add_raw(db, RawPosSale, run_id, list(csv.DictReader(f)), lambda r: r["sale_id"])
    with (files / "feedback.csv").open(newline="", encoding="utf-8") as f:
        add_raw(db, RawFeedback, run_id, list(csv.DictReader(f)), lambda r: r["feedback_id"])
    orders = json.loads((files / "online_orders.json").read_text(encoding="utf-8"))
    columns = ("order_id", "order_date", "product_code", "region_code", "customer_id",
               "quantity", "unit_price", "order_status")
    orders = [{c: order.get(c) for c in columns} for order in orders]  # a missing key -> None
    add_raw(db, RawOnlineOrder, run_id, orders, lambda r: r["order_id"])
    add_raw(db, RawInventory, run_id, inventory_seed_rows(), inventory_id)


def count(db: Session, table: type) -> int:
    return db.scalar(select(func.count()).select_from(table))


# --- The full sample against the answer keys ---------------------------------------------
@needs_sample
def test_counts_match_the_manifest(db: Session, run: PipelineRun) -> None:
    load_sample(db, run.run_id)
    manifest = json.loads((GENERATOR / "expected" / "manifest.json").read_text())

    result = validate_run(db, run.run_id)

    for source, expected in manifest["sources"].items():
        assert result[source] == {
            "raw": expected["raw_rows"],
            "clean": expected["expected_loaded"],
            "rejected": expected["expected_rejected"],
            "fixed": expected["expected_fixed"],
        }, source
    totals = manifest["totals"]
    assert count(db, CleanPosSale) + count(db, CleanOnlineOrder) == totals["expected_loaded_sales"]
    assert count(db, CleanFeedback) == totals["expected_loaded_feedback"]
    assert count(db, CleanInventory) == totals["expected_loaded_inventory"]


@needs_sample
def test_rejected_rows_are_exactly_the_injected_issues(db: Session, run: PipelineRun) -> None:
    load_sample(db, run.run_id)
    with (GENERATOR / "expected" / "injected_issues.csv").open(newline="") as f:
        expected = Counter(
            (r["source_name"], r["source_record_id"], r["rule"])
            for r in csv.DictReader(f) if r["expected_action"] == "reject"
        )

    validate_run(db, run.run_id)

    rejected = db.execute(
        select(RejectedRecord.source_name, RejectedRecord.source_record_id, RejectedRecord.rule)
    ).all()
    assert Counter(map(tuple, rejected)) == expected


@needs_sample
def test_revenue_matches_the_manifest(db: Session, run: PipelineRun) -> None:
    load_sample(db, run.run_id)
    manifest = json.loads((GENERATOR / "expected" / "manifest.json").read_text())

    validate_run(db, run.run_id)

    for table, source in ((CleanPosSale, "pos_csv"), (CleanOnlineOrder, "orders_api")):
        revenue = sum(q * p for q, p in db.execute(select(table.quantity, table.unit_price)))
        assert revenue == Decimal(str(manifest["sources"][source]["expected_revenue"])), source


@needs_sample
def test_fixed_rows_are_loaded_standardised(db: Session, run: PipelineRun) -> None:
    load_sample(db, run.run_id)
    with (GENERATOR / "expected" / "injected_issues.csv").open(newline="") as f:
        fixes = [r for r in csv.DictReader(f) if r["expected_action"] == "fix"]

    validate_run(db, run.run_id)

    tables = {"pos_csv": (CleanPosSale, "sale_id"), "orders_api": (CleanOnlineOrder, "order_id"),
              "feedback_csv": (CleanFeedback, "feedback_id")}
    for fix in fixes:
        table, id_column = tables[fix["source_name"]]
        row = db.scalars(
            select(table).where(getattr(table, id_column) == fix["source_record_id"])
        ).one()
        if fix["rule"] == "date_format":
            day, month, year = fix["detail"].split("/")
            assert row.sale_date == date(int(year), int(month), int(day))
        elif fix["source_name"] == "feedback_csv":
            assert row.channel == re.sub(r"[\s-]+", "_", fix["detail"].lower())  # in_store, online
        else:
            assert fix["detail"].strip().upper() in (row.product_code, row.region_code)


# --- One rule at a time (Annick's VAL checks) -------------------------------------------
GOOD_SALE = dict(sale_id="S000001", sale_date="2026-11-02", product_code="P003",
                 region_code="RW-KGL", customer_id="4821", quantity="3", unit_price="49.90")
GOOD_FEEDBACK = dict(feedback_id="F000001", feedback_date="2026-11-03", customer_id="4821",
                     product_code="P003", rating="5", channel="in_store", comment="Great")


def validate_one_sale(db: Session, run: PipelineRun, **changes) -> RejectedRecord | CleanPosSale:
    add_raw(db, RawPosSale, run.run_id, [{**GOOD_SALE, **changes}], lambda r: r["sale_id"])
    validate_run(db, run.run_id)
    rejected = db.scalars(select(RejectedRecord)).one_or_none()
    return rejected or db.scalars(select(CleanPosSale)).one()


@pytest.mark.parametrize(("changes", "rule"), [
    ({"product_code": ""}, "missing_value"),            # VAL-01
    ({"product_code": None}, "missing_value"),
    ({"quantity": "three"}, "invalid_number"),          # VAL-02
    ({"sale_date": "not-a-date"}, "invalid_date"),      # VAL-03
    ({"sale_date": "2026-02-30"}, "invalid_date"),
    ({"sale_date": "2099-01-01"}, "date_out_of_range"),
    ({"region_code": "GH-XXX"}, "unknown_code"),
    ({"product_code": "P999"}, "unknown_code"),
    ({"unit_price": "-49.90"}, "out_of_range"),
    ({"quantity": "0"}, "out_of_range"),
    ({"customer_id": "123"}, "out_of_range"),
    ({"customer_id": ""}, "missing_value"),
    # Too big for the clean columns (NUMERIC(10, 2), INTEGER): rejected, not a failed run
    ({"unit_price": "123456789"}, "out_of_range"),
    ({"unit_price": "1e999999"}, "out_of_range"),
    ({"quantity": "99999999999"}, "out_of_range"),
    ({"unit_price": "NaN"}, "invalid_number"),
])
def test_a_bad_sale_is_rejected_with_its_rule(
    db: Session, run: PipelineRun, changes: dict, rule: str
) -> None:
    rejected = validate_one_sale(db, run, **changes)

    assert isinstance(rejected, RejectedRecord)
    assert rejected.rule == rule
    assert rejected.reason
    assert rejected.source_name == "pos_csv"
    assert rejected.raw_payload == {**GOOD_SALE, **changes}  # the original row, unchanged
    assert count(db, CleanPosSale) == 0


def test_duplicate_keeps_the_first_copy(db: Session, run: PipelineRun) -> None:  # VAL-04
    add_raw(db, RawPosSale, run.run_id, [GOOD_SALE, GOOD_SALE], lambda r: r["sale_id"])

    result = validate_run(db, run.run_id)

    assert result["pos_csv"] == {"raw": 2, "clean": 1, "rejected": 1, "fixed": 0}
    assert db.scalars(select(RejectedRecord.rule)).one() == "duplicate"


@pytest.mark.parametrize(("changes", "column", "expected"), [  # VAL-05
    ({"sale_date": "02/11/2026"}, "sale_date", date(2026, 11, 2)),
    ({"product_code": " p003 "}, "product_code", "P003"),
    ({"region_code": "rw-kgl"}, "region_code", "RW-KGL"),
])
def test_a_fixable_sale_is_cleaned_not_rejected(
    db: Session, run: PipelineRun, changes: dict, column: str, expected: object
) -> None:
    clean = validate_one_sale(db, run, **changes)

    assert isinstance(clean, CleanPosSale)
    assert getattr(clean, column) == expected
    assert count(db, RejectedRecord) == 0


def test_a_good_sale_is_typed(db: Session, run: PipelineRun) -> None:
    clean = validate_one_sale(db, run)

    assert (clean.sale_date, clean.customer_id, clean.quantity, clean.unit_price) == (
        date(2026, 11, 2), 4821, 3, Decimal("49.90"))
    assert (clean.source_name, clean.source_record_id) == ("pos_csv", "S000001")


@pytest.mark.parametrize(("changes", "rule"), [  # VAL-06
    ({"rating": "7"}, "out_of_range"),
    ({"rating": "0"}, "out_of_range"),
    ({"customer_id": ""}, "missing_value"),
    ({"channel": "phone"}, "unknown_code"),
])
def test_bad_feedback_is_rejected(db: Session, run: PipelineRun, changes: dict, rule: str) -> None:
    add_raw(db, RawFeedback, run.run_id, [{**GOOD_FEEDBACK, **changes}], lambda r: r["feedback_id"])

    validate_run(db, run.run_id)

    assert db.scalars(select(RejectedRecord.rule)).one() == rule
    assert count(db, CleanFeedback) == 0


def test_feedback_channel_and_empty_comment(db: Session, run: PipelineRun) -> None:
    add_raw(db, RawFeedback, run.run_id, [{**GOOD_FEEDBACK, "channel": "in-store", "comment": ""}],
            lambda r: r["feedback_id"])

    result = validate_run(db, run.run_id)

    clean = db.scalars(select(CleanFeedback)).one()
    assert (clean.channel, clean.comment) == ("in_store", None)  # empty comment -> NULL
    assert result["feedback_csv"]["fixed"] == 1


def test_the_largest_allowed_values_are_kept(db: Session, run: PipelineRun) -> None:
    clean = validate_one_sale(db, run, unit_price="99999999.99", quantity="2147483647")

    assert isinstance(clean, CleanPosSale)
    assert (clean.unit_price, clean.quantity) == (Decimal("99999999.99"), 2147483647)


def test_clean_rows_keep_the_raw_source_record_id(db: Session, run: PipelineRun) -> None:
    add_raw(db, RawPosSale, run.run_id, [{**GOOD_SALE, "sale_id": " S000001 "}],
            lambda r: r["sale_id"])

    validate_run(db, run.run_id)

    clean = db.scalars(select(CleanPosSale)).one()
    assert (clean.sale_id, clean.source_record_id) == ("S000001", " S000001 ")


def test_huge_stock_is_rejected(db: Session, run: PipelineRun) -> None:
    row = dict(snapshot_date="2026-09-15", product_code="P001", region_code="GH-ACC",
               stock_on_hand="99999999999", unit_cost="12.00")
    add_raw(db, RawInventory, run.run_id, [row], inventory_id)

    validate_run(db, run.run_id)

    assert db.scalars(select(RejectedRecord.rule)).one() == "out_of_range"


def test_inventory_for_a_service_is_rejected(db: Session, run: PipelineRun) -> None:
    row = dict(snapshot_date="2026-09-15", product_code="P005", region_code="GH-ACC",
               stock_on_hand="10", unit_cost="60.00")
    add_raw(db, RawInventory, run.run_id, [row], inventory_id)

    validate_run(db, run.run_id)

    rejected = db.scalars(select(RejectedRecord)).one()
    assert (rejected.source_name, rejected.rule) == ("inventory_db", "unknown_code")


# --- The run ----------------------------------------------------------------------------
def test_the_caller_owns_the_status_and_the_commit(db: Session, run: PipelineRun) -> None:
    add_raw(db, RawPosSale, run.run_id, [GOOD_SALE], lambda r: r["sale_id"])

    validate_run(db, run.run_id)
    assert count(db, CleanPosSale) == 1  # added to the session...
    db.rollback()

    db.refresh(run)
    assert run.status == "ingested"      # ...status untouched
    assert count(db, CleanPosSale) == 0  # ...and nothing committed


def test_only_an_ingested_run_can_be_validated(db: Session, run: PipelineRun) -> None:
    run.status = "running"
    db.commit()

    with pytest.raises(RunNotIngestedError):
        validate_run(db, run.run_id)
    with pytest.raises(RunNotIngestedError):
        validate_run(db, uuid.uuid4())


def test_other_runs_are_not_touched(db: Session, run: PipelineRun) -> None:
    other = PipelineRun(triggered_by=run.triggered_by, status="failed")
    db.add(other)
    db.commit()
    add_raw(db, RawPosSale, other.run_id, [GOOD_SALE], lambda r: r["sale_id"])

    result = validate_run(db, run.run_id)

    assert result["pos_csv"]["raw"] == 0
    assert count(db, CleanPosSale) == 0