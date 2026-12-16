"""Clean staging tables and rejected records (staging contract).

Prince's validation step writes each validated row, typed, to a clean_* table and each
failed row to rejected_records. David's ETL reads only the clean_* tables.
"""

import uuid
from datetime import date, datetime
from decimal import Decimal
from typing import Any

from sqlalchemy import (
    JSON,
    BigInteger,
    CheckConstraint,
    Date,
    DateTime,
    ForeignKey,
    Integer,
    Numeric,
    SmallInteger,
    Text,
    UniqueConstraint,
    Uuid,
    func,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base
from app.models.pipeline_run import STAGING_SCHEMA
from app.models.raw_staging import RawStagingMixin

Money = Numeric(10, 2)


class CleanStagingMixin(RawStagingMixin):
    """Same metadata columns as the raw tables, but a validated row always has its ID."""

    source_record_id: Mapped[str] = mapped_column(Text, sort_order=-20)


class CleanPosSale(CleanStagingMixin, Base):
    __tablename__ = "clean_pos_sales"
    __table_args__ = (UniqueConstraint("run_id", "sale_id"), {"schema": STAGING_SCHEMA})
    SOURCE_NAME = "pos_csv"

    sale_id: Mapped[str] = mapped_column(Text)
    sale_date: Mapped[date] = mapped_column(Date)
    product_code: Mapped[str] = mapped_column(Text)
    region_code: Mapped[str] = mapped_column(Text)
    customer_id: Mapped[int] = mapped_column(Integer)
    quantity: Mapped[int] = mapped_column(Integer)
    unit_price: Mapped[Decimal] = mapped_column(Money)


class CleanOnlineOrder(CleanStagingMixin, Base):
    __tablename__ = "clean_online_orders"
    __table_args__ = (UniqueConstraint("run_id", "order_id"), {"schema": STAGING_SCHEMA})
    SOURCE_NAME = "orders_api"

    order_id: Mapped[str] = mapped_column(Text)
    order_date: Mapped[date] = mapped_column(Date)
    product_code: Mapped[str] = mapped_column(Text)
    region_code: Mapped[str] = mapped_column(Text)
    customer_id: Mapped[int] = mapped_column(Integer)
    quantity: Mapped[int] = mapped_column(Integer)
    unit_price: Mapped[Decimal] = mapped_column(Money)
    order_status: Mapped[str] = mapped_column(Text)


class CleanInventory(CleanStagingMixin, Base):
    __tablename__ = "clean_inventory"
    __table_args__ = (
        UniqueConstraint("run_id", "snapshot_date", "product_code", "region_code"),
        {"schema": STAGING_SCHEMA},
    )
    SOURCE_NAME = "inventory_db"

    snapshot_date: Mapped[date] = mapped_column(Date)
    product_code: Mapped[str] = mapped_column(Text)
    region_code: Mapped[str] = mapped_column(Text)
    stock_on_hand: Mapped[int] = mapped_column(Integer)
    unit_cost: Mapped[Decimal] = mapped_column(Money)


class CleanFeedback(CleanStagingMixin, Base):
    __tablename__ = "clean_feedback"
    __table_args__ = (
        UniqueConstraint("run_id", "feedback_id"),
        CheckConstraint("rating BETWEEN 1 AND 5", name="rating_1_to_5"),
        {"schema": STAGING_SCHEMA},
    )
    SOURCE_NAME = "feedback_csv"

    feedback_id: Mapped[str] = mapped_column(Text)
    feedback_date: Mapped[date] = mapped_column(Date)
    customer_id: Mapped[int] = mapped_column(Integer)
    product_code: Mapped[str] = mapped_column(Text)
    rating: Mapped[int] = mapped_column(SmallInteger)
    channel: Mapped[str] = mapped_column(Text)
    comment: Mapped[str | None] = mapped_column(Text)


class RejectedRecord(Base):
    """A row that failed validation: which rule, why, and the original row unchanged."""

    __tablename__ = "rejected_records"
    __table_args__ = {"schema": STAGING_SCHEMA}

    id: Mapped[int] = mapped_column(BigInteger().with_variant(Integer, "sqlite"), primary_key=True)
    run_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey(f"{STAGING_SCHEMA}.pipeline_runs.run_id"), index=True
    )
    source_name: Mapped[str] = mapped_column(Text)
    source_record_id: Mapped[str | None] = mapped_column(Text)
    rule: Mapped[str] = mapped_column(Text)
    reason: Mapped[str] = mapped_column(Text)
    raw_payload: Mapped[dict[str, Any]] = mapped_column(JSON().with_variant(JSONB(), "postgresql"))
    rejected_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )
