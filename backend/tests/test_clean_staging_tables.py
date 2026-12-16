from collections.abc import Callable
from datetime import date
from decimal import Decimal

import pytest
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.db.base import Base
from app.models import (
    CleanFeedback,
    CleanInventory,
    CleanOnlineOrder,
    CleanPosSale,
    PipelineRun,
    RejectedRecord,
    User,
    UserRole,
)

METADATA_COLUMNS = ["id", "run_id", "source_name", "source_record_id", "ingested_at"]

# Business columns, Python types and "unique per run" keys from the staging contract.
CONTRACT = {
    CleanPosSale: {
        "sale_id": str, "sale_date": date, "product_code": str, "region_code": str,
        "customer_id": int, "quantity": int, "unit_price": Decimal,
    },
    CleanOnlineOrder: {
        "order_id": str, "order_date": date, "product_code": str, "region_code": str,
        "customer_id": int, "quantity": int, "unit_price": Decimal, "order_status": str,
    },
    CleanInventory: {
        "snapshot_date": date, "product_code": str, "region_code": str, "stock_on_hand": int,
        "unit_cost": Decimal,
    },
    CleanFeedback: {
        "feedback_id": str, "feedback_date": date, "customer_id": int, "product_code": str,
        "rating": int, "channel": str, "comment": str,
    },
}
UNIQUE_PER_RUN = {
    CleanPosSale: ("run_id", "sale_id"),
    CleanOnlineOrder: ("run_id", "order_id"),
    CleanInventory: ("run_id", "snapshot_date", "product_code", "region_code"),
    CleanFeedback: ("run_id", "feedback_id"),
}

VALID = {
    CleanPosSale: dict(
        sale_id="S000123", sale_date=date(2026, 11, 2), product_code="P003",
        region_code="RW-KGL", customer_id=4821, quantity=3, unit_price=Decimal("49.90"),
    ),
    CleanOnlineOrder: dict(
        order_id="O000045", order_date=date(2026, 11, 2), product_code="P001",
        region_code="GH-ACC", customer_id=1307, quantity=2, unit_price=Decimal("24.50"),
        order_status="completed",
    ),
    CleanInventory: dict(
        snapshot_date=date(2026, 11, 2), product_code="P002", region_code="GH-KUM",
        stock_on_hand=140, unit_cost=Decimal("18.00"),
    ),
    CleanFeedback: dict(
        feedback_id="F000078", feedback_date=date(2026, 11, 3), customer_id=4821,
        product_code="P003", rating=4, channel="in_store", comment="Good value for money",
    ),
}
RECORD_ID = {CleanPosSale: "S000123", CleanOnlineOrder: "O000045",
             CleanInventory: "2026-11-02|P002|GH-KUM", CleanFeedback: "F000078"}

models = pytest.mark.parametrize("model", list(CONTRACT), ids=lambda m: m.__tablename__)


@pytest.fixture
def make_run(db: Session, make_user: Callable[..., User]) -> Callable[[], PipelineRun]:
    admin = make_user(email="admin@amalitech.com", role=UserRole.ADMIN)

    def _make_run() -> PipelineRun:
        run = PipelineRun(triggered_by=admin.id, status="failed")  # finished: many allowed
        db.add(run)
        db.commit()
        return run

    return _make_run


def add_clean(db: Session, model: type[Base], run: PipelineRun, **changes: object) -> None:
    db.add(model(run_id=run.run_id, source_record_id=RECORD_ID[model], **VALID[model] | changes))
    db.commit()


@models
def test_columns_and_types_match_the_contract(model: type[Base]) -> None:
    table = model.__table__

    assert [c.name for c in table.columns] == METADATA_COLUMNS + list(CONTRACT[model])
    assert table.schema == "staging"
    for name, python_type in CONTRACT[model].items():
        assert table.columns[name].type.python_type is python_type, name


@models
def test_valid_row_is_stored_typed(
    db: Session, make_run: Callable[[], PipelineRun], model: type[Base]
) -> None:
    add_clean(db, model, make_run())

    stored = db.scalar(select(model))
    assert {name: getattr(stored, name) for name in VALID[model]} == VALID[model]


@models
def test_same_record_twice_in_one_run_is_rejected(
    db: Session, make_run: Callable[[], PipelineRun], model: type[Base]
) -> None:
    run = make_run()
    add_clean(db, model, run)

    with pytest.raises(IntegrityError):
        add_clean(db, model, run)


@models
def test_same_record_in_another_run_is_allowed(
    db: Session, make_run: Callable[[], PipelineRun], model: type[Base]
) -> None:
    add_clean(db, model, make_run())
    add_clean(db, model, make_run())

    assert len(db.scalars(select(model)).all()) == 2


@models
def test_unique_key_is_the_contract_key(model: type[Base]) -> None:
    keys = {
        tuple(c.name for c in constraint.columns)
        for constraint in model.__table__.constraints
        if constraint.__class__.__name__ == "UniqueConstraint"
    }

    assert keys == {UNIQUE_PER_RUN[model]}


@pytest.mark.parametrize("rating", [0, 6])
def test_rating_outside_1_to_5_is_rejected(
    db: Session, make_run: Callable[[], PipelineRun], rating: int
) -> None:
    with pytest.raises(IntegrityError):
        add_clean(db, CleanFeedback, make_run(), rating=rating)


def test_feedback_comment_is_optional(db: Session, make_run: Callable[[], PipelineRun]) -> None:
    add_clean(db, CleanFeedback, make_run(), comment=None)

    assert db.scalar(select(CleanFeedback)).comment is None


@models
def test_required_values_cannot_be_missing(
    db: Session, make_run: Callable[[], PipelineRun], model: type[Base]
) -> None:
    first_business_column = next(iter(CONTRACT[model]))

    with pytest.raises(IntegrityError):
        add_clean(db, model, make_run(), **{first_business_column: None})


def test_rejected_record_keeps_the_original_row(
    db: Session, make_run: Callable[[], PipelineRun]
) -> None:
    run = make_run()
    raw = {"sale_id": "S000124", "sale_date": "not-a-date", "quantity": "three"}
    db.add(
        RejectedRecord(
            run_id=run.run_id,
            source_name="pos_csv",
            source_record_id="S000124",
            rule="invalid_date",
            reason="sale_date 'not-a-date' is not YYYY-MM-DD",
            raw_payload=raw,
        )
    )
    db.commit()

    stored = db.scalar(select(RejectedRecord))
    assert stored.raw_payload == raw
    assert stored.rejected_at is not None


def test_rejected_record_without_an_id_is_allowed(
    db: Session, make_run: Callable[[], PipelineRun]
) -> None:
    db.add(
        RejectedRecord(
            run_id=make_run().run_id, source_name="feedback_csv", rule="missing_value",
            reason="feedback_id is empty", raw_payload={"feedback_id": ""},
        )
    )
    db.commit()

    assert db.scalar(select(RejectedRecord)).source_record_id is None


@pytest.mark.parametrize("model", [*CONTRACT, RejectedRecord], ids=lambda m: m.__tablename__)
def test_run_id_is_indexed(model: type[Base]) -> None:
    indexed = {tuple(c.name for c in index.columns) for index in model.__table__.indexes}

    assert ("run_id",) in indexed
