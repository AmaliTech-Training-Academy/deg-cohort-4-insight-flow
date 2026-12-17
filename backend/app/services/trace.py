"""Trace a dashboard number back to the rows behind it (US-14).

The sales rows come from the warehouse (fact_sales keeps each row's source, record id
and run); the run and file details come from the operational database. The two are
different databases, so they are joined here by run_id.

Filters match the metrics endpoints, so the rows add up to the number on the dashboard.
"""

import logging
import uuid
from datetime import date

from sqlalchemy import select, text
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.models import PipelineRun, UploadedFile
from app.services.metrics import MetricsUnavailableError, _warehouse_engine

logger = logging.getLogger(__name__)

# Which kind of uploaded file feeds each warehouse source (online orders come from a feed).
SOURCE_UPLOAD_KIND = {"pos_csv": "pos_sales", "feedback_csv": "feedback"}

SALES_FROM = """
FROM fact_sales f
JOIN dim_date    d ON f.date_key    = d.date_key
JOIN dim_product p ON f.product_key = p.product_key
JOIN dim_region  r ON f.region_key  = r.region_key
JOIN dim_channel c ON f.channel_key = c.channel_key
"""


def _where(filters: dict) -> tuple[str, dict]:
    """WHERE clause for the filters that are set. Values are bound, never pasted in."""
    columns = {
        "start_date": "d.full_date >= :start_date",
        "end_date": "d.full_date <= :end_date",
        "region": "r.region_name = :region",
        "country": "r.country = :country",
        "product": "p.product_name = :product",
    }
    used = {name: value for name, value in filters.items() if value is not None}
    if not used:
        return "", {}
    return "WHERE " + " AND ".join(columns[name] for name in used), used


def _runs_and_files(db: Session, run_ids: set[uuid.UUID]) -> tuple[dict, dict]:
    """Run details and uploaded file names for these runs, from the operational database."""
    if not run_ids:
        return {}, {}
    runs = {
        run.run_id: {"run_id": run.run_id, "started_at": run.started_at, "status": run.status}
        for run in db.scalars(select(PipelineRun).where(PipelineRun.run_id.in_(run_ids)))
    }
    files: dict[tuple[uuid.UUID, str], list[str]] = {}
    found = db.execute(
        select(UploadedFile.run_id, UploadedFile.kind, UploadedFile.original_filename)
        .where(UploadedFile.run_id.in_(run_ids))
        .order_by(UploadedFile.uploaded_at)
    )
    for run_id, kind, filename in found:
        files.setdefault((run_id, kind), []).append(filename)
    return runs, files


def trace_sales(
    db: Session,
    *,
    start_date: date | None = None,
    end_date: date | None = None,
    region: str | None = None,
    country: str | None = None,
    product: str | None = None,
    limit: int = 50,
    offset: int = 0,
) -> dict:
    """One page of the sales behind the revenue and sales figures, oldest day first.

    total_rows and total_amount cover every matching row (not just this page), so
    they equal the dashboard's sales count and revenue for the same filters.
    """
    filters = {
        "start_date": start_date, "end_date": end_date,
        "region": region, "country": country, "product": product,
    }
    where, params = _where(filters)
    try:
        with _warehouse_engine().connect() as conn:
            total_rows, total_amount = conn.execute(
                text(f"SELECT count(*), coalesce(sum(f.total_amount), 0) {SALES_FROM} {where}"),
                params,
            ).one()
            page = conn.execute(
                text(
                    "SELECT f.source_record_id, f.source_name, d.full_date, p.product_name,"
                    " r.region_name, r.country, c.channel_code, f.quantity, f.unit_price,"
                    f" f.total_amount, f.run_id {SALES_FROM} {where}"
                    " ORDER BY d.full_date, f.source_name, f.source_record_id"
                    " LIMIT :limit OFFSET :offset"
                ),
                {**params, "limit": limit, "offset": offset},
            ).all()
    except SQLAlchemyError as exc:
        logger.error("Warehouse trace query failed (%s)", type(exc).__name__)
        raise MetricsUnavailableError("The warehouse could not be read") from None

    runs, files = _runs_and_files(db, {row.run_id for row in page})
    items = [
        {
            "record_id": row.source_record_id,
            "source": row.source_name,
            "date": row.full_date,
            "product": row.product_name,
            "region": row.region_name,
            "country": row.country,
            "channel": row.channel_code,
            "quantity": row.quantity,
            "unit_price": float(row.unit_price),
            "amount": float(row.total_amount),
            "run": runs.get(row.run_id),
            "files": files.get((row.run_id, SOURCE_UPLOAD_KIND.get(row.source_name, "")), []),
        }
        for row in page
    ]
    return {
        "filters": filters,
        "total_rows": total_rows,
        "total_amount": round(float(total_amount), 2),
        "limit": limit,
        "offset": offset,
        "items": items,
    }
