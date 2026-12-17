"""Dashboard metrics (US-08 to US-12), as agreed in data-engineering/API_CONTRACT.md.

Every logged-in user (ADMIN or USER) may read them. A bad parameter answers 400 with
{"detail": "..."} (see the handler in main.py); a warehouse that is not configured or
not reachable answers 503. Empty data is a normal 200 with empty lists.
"""

from collections.abc import Callable
from datetime import date
from functools import partial
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.orm import Session

from app.api.deps import get_current_user
from app.db.session import get_db
from app.schemas.metrics import MetricResponse, SalesTracePage
from app.services import metrics, trace
from app.services.metrics import MetricsUnavailableError

router = APIRouter(
    prefix="/metrics", tags=["metrics"], dependencies=[Depends(get_current_user)]
)

Region = Literal["Ghana-Accra", "Ghana-Kumasi", "Rwanda-Kigali", "Rwanda-Huye"]
Country = Literal["Ghana", "Rwanda"]

StartDate = Annotated[date | None, Query(description="First day, YYYY-MM-DD (inclusive)")]
EndDate = Annotated[date | None, Query(description="Last day, YYYY-MM-DD (inclusive)")]
RegionFilter = Annotated[Region | None, Query()]
CountryFilter = Annotated[Country | None, Query()]
DbSession = Annotated[Session, Depends(get_db)]


def _answer(compute: Callable[..., dict], start_date: date | None, end_date: date | None,
            **filters) -> dict:
    """Check the date range, compute the metric, and turn "not available" into 503."""
    if start_date and end_date and start_date > end_date:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="start_date must be on or before end_date",
        )
    try:
        return compute(start_date=start_date, end_date=end_date, **filters)
    except MetricsUnavailableError as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail=str(exc)
        ) from None


@router.get("/daily-revenue", response_model=MetricResponse)
def daily_revenue(
    start_date: StartDate = None,
    end_date: EndDate = None,
    region: RegionFilter = None,
    country: CountryFilter = None,
) -> dict:
    """Revenue per day (US-08). Days without sales are included with 0."""
    return _answer(metrics.daily_revenue, start_date, end_date, region=region, country=country)


@router.get("/top-products", response_model=MetricResponse)
def top_products(
    start_date: StartDate = None,
    end_date: EndDate = None,
    region: RegionFilter = None,
    country: CountryFilter = None,
    limit: Annotated[int, Query(ge=1, le=50)] = 5,
    by: Literal["revenue", "units"] = "revenue",
) -> dict:
    """Best-selling products by revenue or units (US-09)."""
    return _answer(
        metrics.top_products, start_date, end_date,
        region=region, country=country, limit=limit, by=by,
    )


@router.get("/satisfaction", response_model=MetricResponse)
def satisfaction(
    start_date: StartDate = None,
    end_date: EndDate = None,
    product: Annotated[str | None, Query(max_length=100)] = None,
) -> dict:
    """Average rating and CSAT per product (US-10). Feedback has no region."""
    return _answer(metrics.satisfaction, start_date, end_date, product=product)


@router.get("/inventory-turnover", response_model=MetricResponse)
def inventory_turnover(
    start_date: StartDate = None,
    end_date: EndDate = None,
    region: RegionFilter = None,
    country: CountryFilter = None,
) -> dict:
    """Units sold / average stock per stocked product."""
    return _answer(
        metrics.inventory_turnover, start_date, end_date, region=region, country=country
    )


@router.get("/regional-comparison", response_model=MetricResponse)
def regional_comparison(
    start_date: StartDate = None,
    end_date: EndDate = None,
    level: Literal["region", "country"] = "region",
) -> dict:
    """Regions or countries side by side, with a monthly breakdown (US-11)."""
    return _answer(metrics.regional_comparison, start_date, end_date, level=level)


@router.get("/trace/sales", response_model=SalesTracePage)
def trace_sales(
    db: DbSession,
    start_date: StartDate = None,
    end_date: EndDate = None,
    region: RegionFilter = None,
    country: CountryFilter = None,
    product: Annotated[str | None, Query(max_length=100)] = None,
    limit: Annotated[int, Query(ge=1, le=100)] = 50,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> dict:
    """The sales behind the revenue and sales figures, with their source, run and file (US-14).

    Same filters as the metrics, so total_rows and total_amount match the dashboard.
    """
    return _answer(
        partial(trace.trace_sales, db), start_date, end_date,
        region=region, country=country, product=product, limit=limit, offset=offset,
    )
