from collections.abc import Callable

import pytest
from sqlalchemy import inspect, select
from sqlalchemy.orm import Session

from app.db.base import Base
from app.models import (
    PipelineRun,
    RawFeedback,
    RawInventory,
    RawOnlineOrder,
    RawPosSale,
    User,
    UserRole,
)

METADATA_COLUMNS = ["id", "run_id", "source_name", "source_record_id", "ingested_at"]

# Business columns and source names exactly as in the staging contract.
CONTRACT = {
    RawPosSale: (
        "pos_csv",
        ["sale_id", "sale_date", "product_code", "region_code", "customer_id", "quantity",
         "unit_price"],
    ),
    RawOnlineOrder: (
        "orders_api",
        ["order_id", "order_date", "product_code", "region_code", "customer_id", "quantity",
         "unit_price", "order_status"],
    ),
    RawInventory: (
        "inventory_db",
        ["snapshot_date", "product_code", "region_code", "stock_on_hand", "unit_cost"],
    ),
    RawFeedback: (
        "feedback_csv",
        ["feedback_id", "feedback_date", "customer_id", "product_code", "rating", "channel",
         "comment"],
    ),
}


@pytest.fixture
def run(db: Session, make_user: Callable[..., User]) -> PipelineRun:
    admin = make_user(email="admin@amalitech.com", role=UserRole.ADMIN)
    pipeline_run = PipelineRun(triggered_by=admin.id)
    db.add(pipeline_run)
    db.commit()
    return pipeline_run


@pytest.mark.parametrize("model", list(CONTRACT), ids=lambda m: m.__tablename__)
def test_columns_match_the_staging_contract(model: type[Base]) -> None:
    columns = [column.name for column in model.__table__.columns]

    assert columns == METADATA_COLUMNS + CONTRACT[model][1]
    assert model.__table__.schema == "staging"


@pytest.mark.parametrize("model", list(CONTRACT), ids=lambda m: m.__tablename__)
def test_business_columns_are_text(model: type[Base]) -> None:
    for name in CONTRACT[model][1]:
        assert model.__table__.columns[name].type.python_type is str, name


@pytest.mark.parametrize("model", list(CONTRACT), ids=lambda m: m.__tablename__)
def test_source_name_defaults_to_the_contract_value(
    db: Session, run: PipelineRun, model: type[Base]
) -> None:
    row = model(run_id=run.run_id, source_record_id="X1")
    db.add(row)
    db.commit()

    assert row.source_name == CONTRACT[model][0]
    assert row.ingested_at is not None


def test_dirty_values_are_stored_exactly_as_received(db: Session, run: PipelineRun) -> None:
    dirty = {
        "sale_id": "S000123",
        "sale_date": "18/10/2026",
        "product_code": "  p003 ",
        "region_code": "",
        "customer_id": "abc",
        "quantity": "three",
        "unit_price": "=1+1",
    }
    db.add(RawPosSale(run_id=run.run_id, source_record_id="S000123", **dirty))
    db.commit()

    stored = db.scalar(select(RawPosSale))
    assert {name: getattr(stored, name) for name in dirty} == dirty


def test_missing_values_and_record_id_are_allowed(db: Session, run: PipelineRun) -> None:
    db.add(RawFeedback(run_id=run.run_id))
    db.commit()

    stored = db.scalar(select(RawFeedback))
    assert stored.source_record_id is None
    assert stored.rating is None


def test_duplicate_records_are_kept_for_validation(db: Session, run: PipelineRun) -> None:
    for _ in range(2):
        db.add(RawPosSale(run_id=run.run_id, source_record_id="S000123", sale_id="S000123"))
    db.commit()

    assert len(db.scalars(select(RawPosSale)).all()) == 2


@pytest.mark.parametrize("model", list(CONTRACT), ids=lambda m: m.__tablename__)
def test_run_id_is_indexed(model: type[Base]) -> None:
    indexed = {tuple(c.name for c in index.columns) for index in model.__table__.indexes}

    assert ("run_id",) in indexed


def test_raw_rows_can_be_read_back_per_run(db: Session, run: PipelineRun) -> None:
    db.add_all([RawOnlineOrder(run_id=run.run_id, order_id=f"O{i}") for i in range(3)])
    db.commit()

    rows = db.scalars(select(RawOnlineOrder).where(RawOnlineOrder.run_id == run.run_id)).all()
    assert sorted(row.order_id for row in rows) == ["O0", "O1", "O2"]
    assert inspect(rows[0]).persistent
