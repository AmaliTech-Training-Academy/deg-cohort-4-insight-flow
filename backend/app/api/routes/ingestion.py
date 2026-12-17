"""Admin-only ingestion: upload CSV files, trigger a pipeline run, follow its status."""

import uuid
from typing import Annotated, Literal

from fastapi import (
    APIRouter,
    BackgroundTasks,
    Depends,
    HTTPException,
    Path,
    Query,
    UploadFile,
    status,
)
from sqlalchemy.orm import Session

from app.api.deps import AdminUser, require_admin
from app.connectors.csv_connector import FileTooLargeError, InvalidCsvError
from app.db.session import get_db
from app.models import PipelineRun, UploadedFile
from app.models.data_source import SOURCE_NAMES
from app.models.uploaded_file import UPLOAD_KINDS
from app.schemas.ingestion import (
    InventoryAddress,
    OrdersAddress,
    RejectedPage,
    RunResponse,
    RunStarted,
    SourceResponse,
    SourceUpdate,
    UploadResponse,
)
from app.services.ingestion import (
    DuplicateUploadError,
    RunActiveError,
    RunNotActiveError,
    RunNotFoundError,
    close_run,
    ingest_all,
    list_runs,
    list_sources,
    save_upload,
    start_run,
)
from app.services.data_sources import set_enabled
from app.services.rejected_rows import list_rejected
from app.services.source_addresses import (
    INVENTORY,
    ORDERS,
    AddressRejectedError,
    clear_address,
    set_inventory_address,
    set_orders_address,
)

# Every route here requires a logged-in ADMIN (401 without a token, 403 for a USER).
router = APIRouter(
    prefix="/ingestion", tags=["ingestion"], dependencies=[Depends(require_admin)]
)

DbSession = Annotated[Session, Depends(get_db)]

# Listed in the API schema so /docs offers a dropdown. Kept as str (not Literal) so
# an unknown kind still gets the documented 404 instead of FastAPI's 422.
UploadKind = Annotated[
    str, Path(description="Which CSV source", json_schema_extra={"enum": list(UPLOAD_KINDS)})
]


@router.post(
    "/uploads/{kind}", response_model=UploadResponse, status_code=status.HTTP_201_CREATED
)
def upload_csv(kind: UploadKind, file: UploadFile, db: DbSession, admin: AdminUser) -> UploadedFile:
    """Check a POS sales or feedback CSV file and save it for the next pipeline run.

    409 if the same file (same content, whatever its name) is already waiting or was
    imported by a run that did not fail.
    """
    if kind not in UPLOAD_KINDS:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Unknown upload kind")
    try:
        return save_upload(db, kind, file.filename, file.file, admin)
    except FileTooLargeError as exc:
        raise HTTPException(
            status_code=status.HTTP_413_CONTENT_TOO_LARGE, detail=str(exc)
        ) from None
    except InvalidCsvError as exc:
        # Our own check messages only (never file content), e.g. "Missing required columns: x".
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT, detail=str(exc)
        ) from None
    except DuplicateUploadError as exc:
        # Same kind and same bytes as a file already waiting or imported: nothing saved.
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc)) from None


@router.post("/runs", response_model=RunStarted, status_code=status.HTTP_202_ACCEPTED)
def trigger_run(db: DbSession, admin: AdminUser, background: BackgroundTasks) -> PipelineRun:
    """Start a pipeline run. Answers at once; ingestion continues in the background."""
    try:
        run = start_run(db, admin)
    except RunActiveError:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT, detail="A pipeline run is already active"
        ) from None
    background.add_task(ingest_all, run.run_id)
    return run


@router.get("/runs", response_model=list[RunResponse])
def run_history(
    db: DbSession,
    limit: Annotated[int, Query(ge=1, le=100)] = 50,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> list[PipelineRun]:
    """Run history, newest first, paginated with limit and offset."""
    return list_runs(db, limit, offset)


@router.get("/runs/{run_id}", response_model=RunResponse)
def get_run(run_id: uuid.UUID, db: DbSession) -> PipelineRun:
    """One run's status and the raw rows it stored per source."""
    run = db.get(PipelineRun, run_id)
    if run is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Run not found")
    return run


@router.get("/runs/{run_id}/rejected", response_model=RejectedPage)
def rejected_rows(
    run_id: uuid.UUID,
    db: DbSession,
    source: Literal["pos_csv", "orders_api", "inventory_db", "feedback_csv"] | None = None,
    limit: Annotated[int, Query(ge=1, le=100)] = 50,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> dict:
    """The rows validation rejected in a run: which rule, why, and the row as received.

    Optionally for one source. counts gives the run's rejected rows per source.
    """
    try:
        return list_rejected(db, run_id, source, limit, offset)
    except RunNotFoundError:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Run not found") from None


@router.post("/runs/{run_id}/fail", response_model=RunResponse)
def fail_run(run_id: uuid.UUID, db: DbSession, admin: AdminUser) -> PipelineRun:
    """Close a stuck run: mark it "failed" so a new run can be triggered.

    For a run left active by a crash. 404 for an unknown run, 409 if it has
    already finished.
    """
    try:
        return close_run(db, run_id, admin)
    except RunNotFoundError:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Run not found") from None
    except RunNotActiveError:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT, detail="The run has already finished"
        ) from None


@router.get("/sources", response_model=list[SourceResponse])
def sources(db: DbSession) -> list[dict]:
    """The four data sources from the staging contract (US-04), with what the next run reads."""
    return list_sources(db)


@router.patch("/sources/{name}", response_model=SourceResponse)
def update_source(name: str, change: SourceUpdate, db: DbSession, admin: AdminUser) -> dict:
    """Turn a source on or off (US-04). The next run skips a source that is off.

    404 for an unknown source name. The change is saved with the admin and the time.
    """
    if name not in SOURCE_NAMES:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Source not found")
    set_enabled(db, name, change.enabled, admin)
    return _source(db, name)


def _source(db: Session, name: str) -> dict:
    return next(source for source in list_sources(db) if source["name"] == name)


def _rejected(exc: AddressRejectedError) -> HTTPException:
    return HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc))


@router.put("/sources/orders_api/address", response_model=SourceResponse)
def set_orders_api_address(change: OrdersAddress, db: DbSession, admin: AdminUser) -> dict:
    """Use a new orders API address (US-04), with the token from the server's .env.

    Only https on a host in ORDERS_API_ALLOWED_HOSTS. The orders are fetched once
    from it first; 400 with the reason if it is refused or does not work, and then
    nothing is saved.
    """
    try:
        set_orders_address(db, change.url, admin)
    except AddressRejectedError as exc:
        raise _rejected(exc) from None
    return _source(db, ORDERS)


@router.put("/sources/inventory_db/address", response_model=SourceResponse)
def set_inventory_db_address(change: InventoryAddress, db: DbSession, admin: AdminUser) -> dict:
    """Use a new inventory database (US-04), with INVENTORY_DB_PASSWORD from .env.

    Only a host in INVENTORY_ALLOWED_HOSTS. The inventory table is read once from it
    first; 400 with the reason if it is refused or does not work, and then nothing
    is saved.
    """
    try:
        set_inventory_address(db, change.host, change.port, change.database, change.user, admin)
    except AddressRejectedError as exc:
        raise _rejected(exc) from None
    return _source(db, INVENTORY)


@router.delete("/sources/{name}/address", response_model=SourceResponse)
def reset_source_address(name: str, db: DbSession, admin: AdminUser) -> dict:
    """Forget the dashboard address: runs use the server's .env address again.

    404 for a source whose address cannot be set in the dashboard.
    """
    if name not in (ORDERS, INVENTORY):
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Source not found")
    clear_address(db, name, admin)
    return _source(db, name)
