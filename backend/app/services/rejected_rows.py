"""The rows validation rejected in a run (US-05, US-15): what was dropped and why."""

import uuid

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models import (
    PipelineRun,
    RawFeedback,
    RawInventory,
    RawOnlineOrder,
    RawPosSale,
    RejectedRecord,
)
from app.services.ingestion import RunNotFoundError

# The four source names of the staging contract, e.g. "pos_csv".
SOURCE_NAMES = tuple(
    table.SOURCE_NAME for table in (RawPosSale, RawOnlineOrder, RawInventory, RawFeedback)
)


def list_rejected(
    db: Session, run_id: uuid.UUID, source: str | None, limit: int, offset: int
) -> dict:
    """One page of a run's rejected rows (oldest first), optionally for one source.

    counts covers the whole run, one entry per source (0 when none were rejected);
    total is how many rows match the source filter, for paging.
    """
    if db.get(PipelineRun, run_id) is None:
        raise RunNotFoundError

    per_source = dict(
        db.execute(
            select(RejectedRecord.source_name, func.count())
            .where(RejectedRecord.run_id == run_id)
            .group_by(RejectedRecord.source_name)
        ).all()
    )
    counts = {name: per_source.get(name, 0) for name in SOURCE_NAMES}

    rows = select(RejectedRecord).where(RejectedRecord.run_id == run_id)
    if source is not None:
        rows = rows.where(RejectedRecord.source_name == source)
    total = db.scalar(select(func.count()).select_from(rows.subquery()))
    items = db.scalars(rows.order_by(RejectedRecord.id).limit(limit).offset(offset)).all()

    return {"run_id": run_id, "counts": counts, "total": total, "items": list(items)}
