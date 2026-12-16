"""Ingestion logic, kept out of the routes."""

import logging
import uuid
from collections.abc import Callable
from typing import BinaryIO

from sqlalchemy import func, insert, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, undefer

from app.connectors.csv_connector import check_filename, parse_csv, read_limited
from app.db.session import SessionLocal
from app.models import PipelineRun, RawFeedback, RawPosSale, UploadedFile, User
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


def list_runs(db: Session, limit: int, offset: int) -> list[PipelineRun]:
    """One page of runs, newest first."""
    return list(
        db.scalars(
            select(PipelineRun).order_by(PipelineRun.started_at.desc()).limit(limit).offset(offset)
        )
    )


def ingest_all(run_id: uuid.UUID, session_factory: Callable[[], Session] = SessionLocal) -> None:
    """Store every pending upload's rows raw under this run, all or nothing.

    Runs in the background after the trigger has answered. On success the run is
    "ingested"; on any error nothing is stored and the run is "failed" with a
    generic message (the details go to the server log only).
    """
    with session_factory() as db:
        try:
            _ingest_pending_uploads(db, run_id)
            db.commit()
        except Exception:
            db.rollback()
            logger.exception("Ingestion failed for run %s", run_id)
            run = db.get(PipelineRun, run_id)
            run.status = "failed"
            run.error_message = "Ingestion failed; the server log has the details"
            run.finished_at = func.now()
            db.commit()


def _ingest_pending_uploads(db: Session, run_id: uuid.UUID) -> None:
    run = db.get(PipelineRun, run_id)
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
        db.execute(
            insert(table),
            [{**row, "run_id": run_id, "source_record_id": row[id_column]} for row in rows],
        )
        counts[upload.kind] += len(rows)
        upload.run_id = run_id  # consumed: never ingested again

    for kind, (_, _, count_column) in RAW_TARGETS.items():
        setattr(run, count_column, counts[kind])
    run.status = "ingested"
