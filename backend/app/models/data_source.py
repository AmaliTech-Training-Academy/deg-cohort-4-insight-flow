from datetime import datetime

from sqlalchemy import Boolean, CheckConstraint, DateTime, ForeignKey, Integer, String, true
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base
from app.models.pipeline_run import STAGING_SCHEMA
from app.models.raw_staging import RawFeedback, RawInventory, RawOnlineOrder, RawPosSale

# The four sources of the staging contract, e.g. "pos_csv" (one row each).
SOURCE_NAMES = tuple(
    table.SOURCE_NAME for table in (RawPosSale, RawOnlineOrder, RawInventory, RawFeedback)
)

_name_list = ", ".join(f"'{name}'" for name in SOURCE_NAMES)


class DataSource(Base):
    """An admin's settings for one data source (US-04).

    enabled: whether runs read it. The address columns, when set, replace the
    server's .env address (orders: orders_api_url; inventory: the inventory_*
    columns). Empty = the .env address, as before. Secrets are never stored here:
    the orders token and the inventory password stay in the server's .env.
    updated_by / updated_at say which admin last changed the source, and when.
    """

    __tablename__ = "data_sources"
    __table_args__ = (
        CheckConstraint(f"name IN ({_name_list})", name="name_valid"),
        {"schema": STAGING_SCHEMA},
    )

    name: Mapped[str] = mapped_column(String(30), primary_key=True)
    enabled: Mapped[bool] = mapped_column(Boolean, default=True, server_default=true())
    orders_api_url: Mapped[str | None] = mapped_column(String(2048))
    inventory_host: Mapped[str | None] = mapped_column(String(255))
    inventory_port: Mapped[int | None] = mapped_column(Integer)
    inventory_database: Mapped[str | None] = mapped_column(String(63))
    inventory_user: Mapped[str | None] = mapped_column(String(63))
    updated_by: Mapped[int | None] = mapped_column(ForeignKey("users.id"))
    updated_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
