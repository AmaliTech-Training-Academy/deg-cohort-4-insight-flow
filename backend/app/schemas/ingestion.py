"""Response shapes for ingestion endpoints."""

import uuid
from datetime import datetime
from typing import Any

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


class RejectedRow(BaseModel):
    """A row that failed validation: which rule, why, and the row exactly as received."""

    model_config = ConfigDict(from_attributes=True)

    source_name: str
    source_record_id: str | None
    rule: str
    reason: str
    raw_payload: dict[str, Any]
    rejected_at: datetime


class RejectedPage(BaseModel):
    """One page of a run's rejected rows, plus the run's rejected count per source."""

    run_id: uuid.UUID
    counts: dict[str, int]
    total: int
    items: list[RejectedRow]


class SourceResponse(BaseModel):
    """One of the four data sources fixed by the staging contract."""

    name: str
    type: str
    description: str
    configured: bool
    pending_uploads: int | None
    enabled: bool  # the admin's switch: runs skip a source that is off
    address: str | None  # an address an admin set in the dashboard (never a secret)
    address_editable: bool  # whether this server lets admins set that address
    updated_at: datetime | None  # when an admin last changed the switch
    updated_by: str | None  # that admin's email


class SourceUpdate(BaseModel):
    """What an admin may change on a source. Unknown fields are refused."""

    model_config = ConfigDict(extra="forbid")

    enabled: bool


class OrdersAddress(BaseModel):
    """A new orders API address: https, on a host the server allows."""

    model_config = ConfigDict(extra="forbid")

    url: str = Field(max_length=2048)


class InventoryAddress(BaseModel):
    """A new inventory database address. The password stays in the server's .env."""

    model_config = ConfigDict(extra="forbid")

    host: str = Field(max_length=255)
    port: int = 5432
    database: str = Field(max_length=63)
    user: str = Field(max_length=63)
