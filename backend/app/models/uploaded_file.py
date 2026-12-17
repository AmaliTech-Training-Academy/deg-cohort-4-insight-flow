import uuid
from datetime import datetime

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    LargeBinary,
    String,
    Uuid,
    func,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base
from app.models.pipeline_run import STAGING_SCHEMA

# The CSV sources an admin can upload (US-01 POS sales, US-03 feedback).
UPLOAD_KINDS = ("pos_sales", "feedback")

_kind_list = ", ".join(f"'{kind}'" for kind in UPLOAD_KINDS)


class UploadedFile(Base):
    """A CSV file that passed the file checks and waits for the next pipeline run.

    run_id is empty while the file is pending; the run that ingests it fills it in,
    so a file is never ingested twice. content_sha256 is the fingerprint of the file's
    bytes: the same file uploaded again is recognised whatever its name.
    """

    __tablename__ = "uploaded_files"
    __table_args__ = (
        CheckConstraint(f"kind IN ({_kind_list})", name="kind_valid"),
        Index("ix_uploaded_files_kind_content_sha256", "kind", "content_sha256"),
        {"schema": STAGING_SCHEMA},
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    kind: Mapped[str] = mapped_column(String(20))
    # Shown to admins only; never used to build a file path.
    original_filename: Mapped[str] = mapped_column(String(255))
    size_bytes: Mapped[int] = mapped_column(Integer)
    row_count: Mapped[int] = mapped_column(Integer)
    # Deferred: loaded only when ingestion reads it, not when uploads are listed.
    content: Mapped[bytes] = mapped_column(LargeBinary, deferred=True)
    content_sha256: Mapped[str] = mapped_column(String(64))
    uploaded_by: Mapped[int] = mapped_column(ForeignKey("users.id"))
    uploaded_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )
    run_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey(f"{STAGING_SCHEMA}.pipeline_runs.run_id"), index=True
    )
