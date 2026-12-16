"""Ingestion logic, kept out of the routes."""

import logging
import uuid
from collections.abc import Callable
from pathlib import Path
from typing import BinaryIO

from sqlalchemy import func, insert, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, undefer

from app.connectors.csv_connector import check_filename, parse_csv, read_limited
from app.connectors.orders_json_connector import read_orders
from app.core.config import get_settings
from app.db.session import SessionLocal
from app.models import (
    PipelineRun,
    RawFeedback,
    RawInventory,
    RawOnlineOrder,
    RawPosSale,
    UploadedFile,
    User,
)
from app.models.pipeline_run import ACTIVE_STATUSES

logger = logging.getLogger(__name__)

MAX_FILENAME_LENGTH = 255

# Upload kind -> (raw table, column used as source_record_id, run column for its row count).
RAW_TARGETS = {
    "pos_sales": (RawPosSale, "sale_id", "pos_sales_rows"),
    "feedback": (RawFeedback, "feedback_id", "feedback_rows"),
}


class RunActiveError(Exception):
    """A pipeline run is already active, so a new one cannot start."""


def list_sources(db: Session) -> list[dict]:
    """The four sources fixed by the staging contract, and whether the next run reads them.

    Names come from the raw tables (the source_name stored on every raw row).
    Inventory has no connector yet, so it is listed as not configured.
    """
    pending = dict(
        db.execute(
            select(UploadedFile.kind, func.count())
            .where(UploadedFile.run_id.is_(None))
            .group_by(UploadedFile.kind)
        ).all()
    )
    return [
        {
            "name": RawPosSale.SOURCE_NAME,
            "type": "csv_upload",
            "description": "POS sales, uploaded as a CSV file",
            "configured": True,
            "pending_uploads": pending.get("pos_sales", 0),
        },
        {
            "name": RawOnlineOrder.SOURCE_NAME,
            "type": "json_file",
            "description": "Online orders, read from a JSON file (ORDERS_JSON_PATH)",
            "configured": get_settings().orders_json_path is not None,
            "pending_uploads": None,
        },
        {
            "name": RawInventory.SOURCE_NAME,
            "type": "database",
            "description": "Inventory snapshot from a database (not connected yet)",
            "configured": False,
            "pending_uploads": None,
        },
        {
            "name": RawFeedback.SOURCE_NAME,
            "type": "csv_upload",
            "description": "Customer feedback, uploaded as a CSV file",
            "configured": True,
            "pending_uploads": pending.get("feedback", 0),
        },
    ]


def save_upload(
    db: Session, kind: str, filename: str | None, stream: BinaryIO, user: User
) -> UploadedFile:
    """Check an uploaded CSV file and save it as pending for the next pipeline run.

    Raises InvalidCsvError (422) or FileTooLargeError (413) from the CSV connector;
    nothing is saved in that case. Rows are only counted here: the pipeline run
    stores them raw later.
    """
    check_filename(filename)
    content = read_limited(stream)
    rows = parse_csv(content, kind)

    upload = UploadedFile(
        kind=kind,
        # Display only: never used as a path, so it is just cut to the column size.
        original_filename=filename[:MAX_FILENAME_LENGTH],
        size_bytes=len(content),
        row_count=len(rows),
        content=content,
        uploaded_by=user.id,
    )
    db.add(upload)
    db.commit()
    db.refresh(upload)  # loads uploaded_at, set by the database
    return upload


def start_run(db: Session, user: User) -> PipelineRun:
    """Create a new run in status "running". Raises RunActiveError if one is active.

    The pre-check gives a clear answer; the database's one-active-run index still
    stops two triggers that arrive at the same moment.
    """
    active = select(PipelineRun.run_id).where(PipelineRun.status.in_(ACTIVE_STATUSES))
    if db.scalar(active) is not None:
        raise RunActiveError
    run = PipelineRun(triggered_by=user.id)
    db.add(run)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise RunActiveError from None
    db.refresh(run)
    return run


def ingest_all(run_id: uuid.UUID, session_factory: Callable[[], Session] = SessionLocal) -> None:
    """Store every source's rows raw under this run, all or nothing.

    Sources: every pending CSV upload, and the online orders feed when
    ORDERS_JSON_PATH is set. Runs in the background after the trigger has
    answered. On success the run is "ingested"; on any error nothing is stored
    and the run is "failed" with a generic message (the details go to the
    server log only).
    """
    orders_path = get_settings().orders_json_path
    with session_factory() as db:
        try:
            run = db.get(PipelineRun, run_id)
            _ingest_pending_uploads(db, run)
            if orders_path is not None:
                _ingest_orders(db, run, orders_path)
            run.status = "ingested"
            db.commit()
        except Exception:
            db.rollback()
            logger.exception("Ingestion failed for run %s", run_id)
            run = db.get(PipelineRun, run_id)
            run.status = "failed"
            run.error_message = "Ingestion failed; the server log has the details"
            run.finished_at = func.now()
            db.commit()


def _ingest_pending_uploads(db: Session, run: PipelineRun) -> None:
    pending = db.scalars(
        select(UploadedFile)
        .where(UploadedFile.run_id.is_(None))
        .order_by(UploadedFile.uploaded_at)
        .options(undefer(UploadedFile.content))
    ).all()

    counts = dict.fromkeys(RAW_TARGETS, 0)
    for upload in pending:
        table, id_column, _ = RAW_TARGETS[upload.kind]
        rows = parse_csv(upload.content, upload.kind)
        _insert_raw(db, table, run, rows, id_column)
        counts[upload.kind] += len(rows)
        upload.run_id = run.run_id  # consumed: never ingested again

    for kind, (_, _, count_column) in RAW_TARGETS.items():
        setattr(run, count_column, counts[kind])


def _ingest_orders(db: Session, run: PipelineRun, path: Path) -> None:
    """The online orders feed (US-02) into raw_online_orders."""
    rows = read_orders(path)
    _insert_raw(db, RawOnlineOrder, run, rows, "order_id")
    run.online_orders_rows = len(rows)


def _insert_raw(
    db: Session, table: type, run: PipelineRun, rows: list[dict], id_column: str
) -> None:
    """Bulk-insert rows as received, tagged with the run and their source record id."""
    if rows:
        db.execute(
            insert(table),
            [{**row, "run_id": run.run_id, "source_record_id": row[id_column]} for row in rows],
        )
