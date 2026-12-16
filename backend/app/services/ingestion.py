"""Ingestion logic, kept out of the routes."""

from typing import BinaryIO

from sqlalchemy.orm import Session

from app.connectors.csv_connector import check_filename, parse_csv, read_limited
from app.models import UploadedFile, User

MAX_FILENAME_LENGTH = 255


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
