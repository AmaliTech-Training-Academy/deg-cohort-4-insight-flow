"""Raw staging tables (staging contract): rows exactly as received, every business column TEXT.

Ingestion does no cleaning: bad values and duplicates are kept so Prince's validation step
can reject them with a reason. Nothing here is unique except the surrogate `id`.
"""

import uuid
from datetime import datetime

from sqlalchemy import BigInteger, DateTime, ForeignKey, Integer, Text, Uuid, func
from sqlalchemy.orm import Mapped, declared_attr, mapped_column

from app.db.base import Base
from app.models.pipeline_run import STAGING_SCHEMA


class RawStagingMixin:
    """The contract's metadata columns, first in every raw table."""

    SOURCE_NAME: str  # set by each table

    # BIGINT in Postgres; SQLite only auto-increments a plain INTEGER key.
    id: Mapped[int] = mapped_column(
        BigInteger().with_variant(Integer, "sqlite"), primary_key=True, sort_order=-50
    )
    run_id: Mapped[uuid.UUID] = mapped_column(
        Uuid,
        ForeignKey(f"{STAGING_SCHEMA}.pipeline_runs.run_id"),
        index=True,
        sort_order=-40,
    )

    @declared_attr
    def source_name(cls) -> Mapped[str]:
        return mapped_column(Text, default=cls.SOURCE_NAME, sort_order=-30)

    source_record_id: Mapped[str | None] = mapped_column(Text, sort_order=-20)
    ingested_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), sort_order=-10
    )


class RawPosSale(RawStagingMixin, Base):
    __tablename__ = "raw_pos_sales"
    __table_args__ = {"schema": STAGING_SCHEMA}
    SOURCE_NAME = "pos_csv"

    sale_id: Mapped[str | None] = mapped_column(Text)
    sale_date: Mapped[str | None] = mapped_column(Text)
    product_code: Mapped[str | None] = mapped_column(Text)
    region_code: Mapped[str | None] = mapped_column(Text)
    customer_id: Mapped[str | None] = mapped_column(Text)
    quantity: Mapped[str | None] = mapped_column(Text)
    unit_price: Mapped[str | None] = mapped_column(Text)


class RawOnlineOrder(RawStagingMixin, Base):
    __tablename__ = "raw_online_orders"
    __table_args__ = {"schema": STAGING_SCHEMA}
    SOURCE_NAME = "orders_api"

    order_id: Mapped[str | None] = mapped_column(Text)
    order_date: Mapped[str | None] = mapped_column(Text)
    product_code: Mapped[str | None] = mapped_column(Text)
    region_code: Mapped[str | None] = mapped_column(Text)
    customer_id: Mapped[str | None] = mapped_column(Text)
    quantity: Mapped[str | None] = mapped_column(Text)
    unit_price: Mapped[str | None] = mapped_column(Text)
    order_status: Mapped[str | None] = mapped_column(Text)


class RawInventory(RawStagingMixin, Base):
    __tablename__ = "raw_inventory"
    __table_args__ = {"schema": STAGING_SCHEMA}
    SOURCE_NAME = "inventory_db"

    snapshot_date: Mapped[str | None] = mapped_column(Text)
    product_code: Mapped[str | None] = mapped_column(Text)
    region_code: Mapped[str | None] = mapped_column(Text)
    stock_on_hand: Mapped[str | None] = mapped_column(Text)
    unit_cost: Mapped[str | None] = mapped_column(Text)


class RawFeedback(RawStagingMixin, Base):
    __tablename__ = "raw_feedback"
    __table_args__ = {"schema": STAGING_SCHEMA}
    SOURCE_NAME = "feedback_csv"

    feedback_id: Mapped[str | None] = mapped_column(Text)
    feedback_date: Mapped[str | None] = mapped_column(Text)
    customer_id: Mapped[str | None] = mapped_column(Text)
    product_code: Mapped[str | None] = mapped_column(Text)
    rating: Mapped[str | None] = mapped_column(Text)
    channel: Mapped[str | None] = mapped_column(Text)
    comment: Mapped[str | None] = mapped_column(Text)
