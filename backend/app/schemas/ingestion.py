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


class RunStarted(BaseModel):
    """Returned at once when a run is triggered; poll GET /runs/{run_id} for progress."""

    model_config = ConfigDict(from_attributes=True)

    run_id: uuid.UUID
    status: str


class RunResponse(BaseModel):
    """A pipeline run and the raw rows it stored per source."""

    model_config = ConfigDict(from_attributes=True)

    run_id: uuid.UUID
    status: str
    triggered_by: int
    started_at: datetime
    finished_at: datetime | None
    pos_sales_rows: int | None
    online_orders_rows: int | None
    feedback_rows: int | None
    inventory_rows: int | None
    error_message: str | None


class SourceResponse(BaseModel):
    """One of the four data sources fixed by the staging contract."""

    name: str
    type: str
    description: str
    configured: bool
    pending_uploads: int | None
