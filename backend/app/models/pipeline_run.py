import uuid
from datetime import datetime

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    Uuid,
    func,
    literal_column,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base

STAGING_SCHEMA = "staging"

# Statuses from the staging contract, in pipeline order (plus "failed").
RUN_STATUSES = ("running", "ingested", "validated", "loaded", "reconciled", "failed")
ACTIVE_STATUSES = ("running", "ingested", "validated", "loaded")

_status_list = ", ".join(f"'{status}'" for status in RUN_STATUSES)
_active_list = ", ".join(f"'{status}'" for status in ACTIVE_STATUSES)


class PipelineRun(Base):
    """One pipeline run: ingest, validate, load and reconcile under a single run_id."""

    __tablename__ = "pipeline_runs"
    __table_args__ = (
        CheckConstraint(f"status IN ({_status_list})", name="status_valid"),
        # At most one active run at a time: a unique index over a constant, limited to
        # active rows, so a second active row would duplicate it.
        Index(
            "uq_pipeline_runs_one_active",
            literal_column("(1)"),
            unique=True,
            postgresql_where=literal_column(f"status IN ({_active_list})"),
            sqlite_where=literal_column(f"status IN ({_active_list})"),
        ),
        {"schema": STAGING_SCHEMA},
    )

    run_id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    status: Mapped[str] = mapped_column(String(20), default="running", server_default="running")
    triggered_by: Mapped[int] = mapped_column(ForeignKey("users.id"))
    started_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # Raw row count per source, filled in by ingestion.
    pos_sales_rows: Mapped[int | None] = mapped_column(Integer)
    online_orders_rows: Mapped[int | None] = mapped_column(Integer)
    feedback_rows: Mapped[int | None] = mapped_column(Integer)
    inventory_rows: Mapped[int | None] = mapped_column(Integer)
    error_message: Mapped[str | None] = mapped_column(Text)
