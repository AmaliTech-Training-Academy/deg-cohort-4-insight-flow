"""Response shape shared by every /api/metrics endpoint (data-engineering/API_CONTRACT.md)."""

import uuid
from datetime import date as Date, datetime
from typing import Any

from pydantic import BaseModel


class MonthlySeries(BaseModel):
    name: str
    values: list[float | None]


class MonthlyBreakdown(BaseModel):
    """Revenue per calendar month for each region or country (grouped bar chart)."""

    labels: list[str]
    series: list[MonthlySeries]


class MetricResponse(BaseModel):
    """labels + values feed Chart.js, summary feeds the metric cards, rows the tables."""

    metric: str
    filters: dict[str, Any]
    labels: list[Any]
    values: list[float | None]
    rows: list[dict[str, Any]]
    summary: dict[str, Any] | None
    monthly: MonthlyBreakdown | None = None  # regional-comparison only


class TraceRun(BaseModel):
    """The pipeline run that loaded a row."""

    run_id: uuid.UUID
    started_at: datetime
    status: str


class SalesTraceRow(BaseModel):
    """One sale behind a dashboard number, with where it came from (US-14)."""

    record_id: str  # the sale or order id in the source, e.g. "S000067"
    source: str  # "pos_csv" or "orders_api"
    date: Date
    product: str
    region: str
    country: str
    channel: str
    quantity: int
    unit_price: float
    amount: float
    run: TraceRun | None  # None if the run is not in this server's history
    files: list[str]  # uploaded files of that run for this source; empty for the orders feed


class SalesTracePage(BaseModel):
    """A page of sales; total_rows and total_amount cover all pages."""

    filters: dict[str, Any]
    total_rows: int
    total_amount: float
    limit: int
    offset: int
    items: list[SalesTraceRow]
