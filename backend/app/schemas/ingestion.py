"""Response shapes for ingestion endpoints."""

import uuid
from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field


class UploadResponse(BaseModel):
    """A CSV file that passed the file checks and waits for the next pipeline run."""

    model_config = ConfigDict(from_attributes=True, populate_by_name=True)

    upload_id: uuid.UUID = Field(validation_alias="id")
    kind: str
    original_filename: str
    size_bytes: int
    row_count: int
    uploaded_at: datetime
