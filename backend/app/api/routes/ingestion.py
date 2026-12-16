"""Admin-only ingestion: upload CSV files that the next pipeline run will ingest."""

from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, UploadFile, status
from sqlalchemy.orm import Session

from app.api.deps import AdminUser, require_admin
from app.connectors.csv_connector import FileTooLargeError, InvalidCsvError
from app.db.session import get_db
from app.models import UploadedFile
from app.models.uploaded_file import UPLOAD_KINDS
from app.schemas.ingestion import UploadResponse
from app.services.ingestion import save_upload

# Every route here requires a logged-in ADMIN (401 without a token, 403 for a USER).
router = APIRouter(
    prefix="/ingestion", tags=["ingestion"], dependencies=[Depends(require_admin)]
)

DbSession = Annotated[Session, Depends(get_db)]


@router.post(
    "/uploads/{kind}", response_model=UploadResponse, status_code=status.HTTP_201_CREATED
)
def upload_csv(kind: str, file: UploadFile, db: DbSession, admin: AdminUser) -> UploadedFile:
    """Check a POS sales or feedback CSV file and save it for the next pipeline run."""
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
