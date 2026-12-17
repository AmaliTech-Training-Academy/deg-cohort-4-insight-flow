"""Ingestion logic, kept out of the routes."""

import hashlib
import logging
import uuid
from collections.abc import Callable
from typing import BinaryIO

from sqlalchemy import URL, func, insert, or_, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, undefer

from app.connectors.csv_connector import check_filename, parse_csv, read_limited
from app.connectors.inventory_connector import read_inventory
from app.connectors.orders_json_connector import fetch_orders, read_orders
from app.core.config import Settings, get_settings
from app.db.session import SessionLocal
from app.services.data_sources import disabled_sources, source_rows, source_settings
from app.services.etl_queue import enqueue_run
from app.services.source_addresses import inventory_address, orders_address
from app.services.validation import validate_run
from app.models import (
    DataSource,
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

# Upload kind -> the source it feeds, so a source that is off also holds back its uploads.
UPLOAD_SOURCE = {"pos_sales": RawPosSale.SOURCE_NAME, "feedback": RawFeedback.SOURCE_NAME}


class RunNotFoundError(Exception):
    """No pipeline run has this id."""


class RunNotActiveError(Exception):
    """The run has already finished (reconciled or failed), so it cannot be closed."""


CLOSED_BY_ADMIN = "Closed by an admin"


class RunActiveError(Exception):
    """A pipeline run is already active, so a new one cannot start."""


class DuplicateUploadError(Exception):
    """The same file (same kind, same bytes) is already waiting or was already imported.

    The message says when, and is safe to show.
    """


def _when(moment) -> str:
    return moment.strftime("%d %b %Y at %H:%M UTC")


def _check_not_uploaded_before(db: Session, kind: str, digest: str) -> None:
    """Raise DuplicateUploadError if this exact file is pending or in a run that did not fail.

    A file whose run failed may be uploaded again: its rows never reached the dashboard.
    """
    earlier = db.execute(
        select(UploadedFile.original_filename, UploadedFile.uploaded_at, PipelineRun.started_at)
        .outerjoin(PipelineRun, UploadedFile.run_id == PipelineRun.run_id)
        .where(
            UploadedFile.kind == kind,
            UploadedFile.content_sha256 == digest,
            or_(UploadedFile.run_id.is_(None), PipelineRun.status != "failed"),
        )
        .order_by(UploadedFile.uploaded_at.desc())
        .limit(1)
    ).first()
    if earlier is None:
        return
    name, uploaded_at, run_started_at = earlier
    first = f"This file was already uploaded on {_when(uploaded_at)} (as {name})"
    if run_started_at is None:
        raise DuplicateUploadError(f"{first}. It is waiting for the next run. Nothing was saved.")
    raise DuplicateUploadError(
        f"{first} and imported in the run of {_when(run_started_at)}. Nothing was saved."
    )


def list_sources(db: Session) -> list[dict]:
    """The four sources fixed by the staging contract, and whether the next run reads them.

    Names come from the raw tables (the source_name stored on every raw row).
    "configured" says whether the server has a setting for that source; the
    .env addresses are never shown. "enabled" is the admin's on/off switch (US-04);
    "address" is an address an admin set in the dashboard (no secrets in it), and
    "address_editable" says whether this server allows that for the source.
    """
    settings = get_settings()
    rows = source_rows(db)
    orders_row, inventory_row = rows.get(RawOnlineOrder.SOURCE_NAME), rows.get(RawInventory.SOURCE_NAME)
    orders_in_dashboard = orders_row is not None and orders_row.orders_api_url is not None
    inventory_in_dashboard = inventory_row is not None and inventory_row.inventory_host is not None
    orders_from_api = orders_in_dashboard or settings.orders_api_url is not None
    pending = dict(
        db.execute(
            select(UploadedFile.kind, func.count())
            .where(UploadedFile.run_id.is_(None))
            .group_by(UploadedFile.kind)
        ).all()
    )
    sources = [
        {
            "name": RawPosSale.SOURCE_NAME,
            "type": "csv_upload",
            "description": "POS sales, uploaded as a CSV file",
            "configured": True,
            "pending_uploads": pending.get("pos_sales", 0),
            "address_editable": False,
        },
        {
            "name": RawOnlineOrder.SOURCE_NAME,
            "type": "api" if orders_from_api else "json_file",
            "description": (
                "Online orders, fetched from the orders API (address set in the dashboard)"
                if orders_in_dashboard
                else "Online orders, fetched from the orders API (ORDERS_API_URL)"
                if orders_from_api
                else "Online orders, read from a JSON file (ORDERS_JSON_PATH)"
            ),
            "configured": orders_from_api or settings.orders_json_path is not None,
            "pending_uploads": None,
            "address_editable": bool(settings.orders_api_allowed_hosts),
        },
        {
            "name": RawInventory.SOURCE_NAME,
            "type": "database",
            "description": (
                "Inventory snapshot, read from a database (address set in the dashboard)"
                if inventory_in_dashboard
                else "Inventory snapshot, read from a database (INVENTORY_DATABASE_URL)"
            ),
            "configured": inventory_in_dashboard or settings.inventory_database_url is not None,
            "pending_uploads": None,
            "address_editable": bool(settings.inventory_allowed_hosts),
        },
        {
            "name": RawFeedback.SOURCE_NAME,
            "type": "csv_upload",
            "description": "Customer feedback, uploaded as a CSV file",
            "configured": True,
            "pending_uploads": pending.get("feedback", 0),
            "address_editable": False,
        },
    ]
    switches = source_settings(db)
    off = {"enabled": True, "address": None, "updated_at": None, "updated_by": None}  # no row yet
    return [source | switches.get(source["name"], off) for source in sources]


def save_upload(
    db: Session, kind: str, filename: str | None, stream: BinaryIO, user: User
) -> UploadedFile:
    """Check an uploaded CSV file and save it as pending for the next pipeline run.

    Raises InvalidCsvError (422) or FileTooLargeError (413) from the CSV connector,
    or DuplicateUploadError (409) when the same file is already waiting or imported;
    nothing is saved in those cases. Rows are only counted here: the pipeline run
    stores them raw later.
    """
    check_filename(filename)
    content = read_limited(stream)
    digest = hashlib.sha256(content).hexdigest()
    _check_not_uploaded_before(db, kind, digest)
    rows = parse_csv(content, kind)

    upload = UploadedFile(
        kind=kind,
        # Display only: never used as a path, so it is just cut to the column size.
        original_filename=filename[:MAX_FILENAME_LENGTH],
        size_bytes=len(content),
        row_count=len(rows),
        content=content,
        content_sha256=digest,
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


def close_run(db: Session, run_id: uuid.UUID, admin: User) -> PipelineRun:
    """Mark an active run "failed" so a new run can start (e.g. after a crash).

    It does not stop work that is still going on: each pipeline step checks the
    status before it saves, so a closed run is never brought back. The update
    only applies while the run is still active, so it cannot overwrite a run
    that finished at the same moment.
    """
    closed = db.execute(
        update(PipelineRun)
        .where(PipelineRun.run_id == run_id, PipelineRun.status.in_(ACTIVE_STATUSES))
        .values(status="failed", error_message=CLOSED_BY_ADMIN, finished_at=func.now())
    )
    if closed.rowcount == 0:
        db.rollback()
        if db.get(PipelineRun, run_id) is None:
            raise RunNotFoundError
        raise RunNotActiveError
    db.commit()
    logger.warning("Run %s closed by admin user %s", run_id, admin.id)
    return db.get(PipelineRun, run_id)  # the commit expired it: loads the saved values


def ingest_all(run_id: uuid.UUID, session_factory: Callable[[], Session] = SessionLocal) -> None:
    """Ingest every source, validate the rows, then hand the run to the ETL worker.

    Sources: every pending CSV upload, the online orders feed (from ORDERS_API_URL,
    or else ORDERS_JSON_PATH) when one is set, and the inventory table when
    INVENTORY_DATABASE_URL is set. Runs in the background after the trigger has
    answered, in two steps with their own transaction:

    1. ingestion: every row stored raw, all or nothing -> "ingested";
    2. validation (validate_run): clean_* and rejected_records -> "validated".

    Only then is the run id queued for the worker. On an error the step's writes
    are undone and the run is "failed" with a generic message (the details go to
    the server log only); raw rows saved by step 1 stay. A run an admin closed
    meanwhile is left as the admin closed it.
    """
    with session_factory() as db:
        if not _ingest_step(db, run_id):
            return
    with session_factory() as db:
        if not _validate_step(db, run_id):
            return
    # Only now, with "validated" saved: the worker must never see a run before its data.
    enqueue_run(run_id)


def _ingest_step(db: Session, run_id: uuid.UUID) -> bool:
    """Store every source's rows raw under the run; True when it is "ingested".

    Sources an admin turned off are skipped: their uploads stay pending for a later
    run, and their row counts stay empty.
    """
    settings = get_settings()
    try:
        run = db.get(PipelineRun, run_id)
        off = disabled_sources(db)
        rows = source_rows(db)
        _ingest_pending_uploads(db, run, off)
        if RawOnlineOrder.SOURCE_NAME not in off:
            _ingest_orders(db, run, settings, rows.get(RawOnlineOrder.SOURCE_NAME))
        inventory_url = inventory_address(rows.get(RawInventory.SOURCE_NAME), settings)
        if inventory_url is not None and RawInventory.SOURCE_NAME not in off:
            _ingest_inventory(db, run, inventory_url)
        # Last step before saving: every source is read, so the lock is held briefly.
        if not _has_status(db, run_id, "running"):
            db.rollback()  # closed by an admin meanwhile: keep nothing
            logger.warning("Run %s was closed during ingestion; rows discarded", run_id)
            return False
        run.status = "ingested"
        db.commit()
        return True
    except Exception:
        db.rollback()
        logger.exception("Ingestion failed for run %s", run_id)
        _mark_failed(db, run_id, "running", "Ingestion failed; the server log has the details")
        return False


def _validate_step(db: Session, run_id: uuid.UUID) -> bool:
    """Prince's validate_run on the ingested rows; True when the run is "validated"."""
    try:
        counts = validate_run(db, run_id)
        if not _has_status(db, run_id, "ingested"):
            db.rollback()  # closed by an admin meanwhile: keep its raw rows only
            logger.warning("Run %s was closed during validation; results discarded", run_id)
            return False
        db.get(PipelineRun, run_id).status = "validated"
        db.commit()
    except Exception:
        db.rollback()
        logger.exception("Validation failed for run %s", run_id)
        _mark_failed(db, run_id, "ingested", "Validation failed; the server log has the details")
        return False
    logger.info("Run %s validated: %s", run_id, counts)
    return True


def _mark_failed(db: Session, run_id: uuid.UUID, expected: str, message: str) -> None:
    """End the run as "failed", unless it already left `expected` (e.g. closed by an admin)."""
    run = db.get(PipelineRun, run_id)
    if run is None or run.status != expected:
        return
    run.status = "failed"
    run.error_message = message
    run.finished_at = func.now()
    db.commit()


def _has_status(db: Session, run_id: uuid.UUID, expected: str) -> bool:
    """Read the run's current status, locking its row until the commit.

    The lock makes an admin's close wait until this transaction ends, so the
    two can never both think they decided the run's final status.
    """
    db.flush()
    current = db.scalar(
        select(PipelineRun.status).where(PipelineRun.run_id == run_id).with_for_update()
    )
    return current == expected


def _ingest_pending_uploads(db: Session, run: PipelineRun, off: set[str]) -> None:
    kinds = [kind for kind in RAW_TARGETS if UPLOAD_SOURCE[kind] not in off]
    pending = db.scalars(
        select(UploadedFile)
        .where(UploadedFile.run_id.is_(None), UploadedFile.kind.in_(kinds))
        .order_by(UploadedFile.uploaded_at)
        .options(undefer(UploadedFile.content))
    ).all()

    counts = dict.fromkeys(kinds, 0)
    for upload in pending:
        table, id_column, _ = RAW_TARGETS[upload.kind]
        rows = parse_csv(upload.content, upload.kind)
        _insert_raw(db, table, run, rows, id_column)
        counts[upload.kind] += len(rows)
        upload.run_id = run.run_id  # consumed: never ingested again

    for kind in kinds:
        setattr(run, RAW_TARGETS[kind][2], counts[kind])


def _ingest_orders(
    db: Session, run: PipelineRun, settings: Settings, source: DataSource | None
) -> None:
    """The online orders feed (US-02) into raw_online_orders: the API, else the file.

    The API address is the one set in the dashboard (checked again against the
    allowed hosts), else ORDERS_API_URL. The token always comes from .env.
    """
    api_url = orders_address(source, settings)
    if api_url is not None:
        token = settings.orders_api_token
        rows = fetch_orders(api_url, token.get_secret_value() if token is not None else None)
    elif settings.orders_json_path is not None:
        rows = read_orders(settings.orders_json_path)
    else:
        return  # no orders source configured
    _insert_raw(db, RawOnlineOrder, run, rows, "order_id")
    run.online_orders_rows = len(rows)


def _ingest_inventory(db: Session, run: PipelineRun, database_url: str | URL) -> None:
    """The inventory table (inventory_db) into raw_inventory."""
    rows = read_inventory(database_url)
    _insert_raw(db, RawInventory, run, rows, "source_record_id")
    run.inventory_rows = len(rows)


def _insert_raw(
    db: Session, table: type, run: PipelineRun, rows: list[dict], id_column: str
) -> None:
    """Bulk-insert rows as received, tagged with the run and their source record id."""
    if rows:
        db.execute(
            insert(table),
            [{**row, "run_id": run.run_id, "source_record_id": row[id_column]} for row in rows],
        )
