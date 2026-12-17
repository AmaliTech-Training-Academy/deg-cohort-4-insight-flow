"""Response shape shared by every /api/metrics endpoint (data-engineering/API_CONTRACT.md)."""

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
