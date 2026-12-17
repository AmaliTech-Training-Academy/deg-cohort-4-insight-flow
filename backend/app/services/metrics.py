"""Business metrics for the dashboard (US-08 to US-12), read from the warehouse.

The formulas live in one place, the analytics team's data-engineering/business_metrics.py
(see API_CONTRACT.md there): this module only loads that file, reads the warehouse
tables it expects, and returns each function's dict unchanged.

The warehouse is opened read-only, with a statement time limit. Its URL never appears
in errors or logs.
"""

import importlib.util
import logging
from functools import lru_cache
from pathlib import Path
from types import ModuleType
from typing import Any

import pandas as pd
from sqlalchemy import Engine, create_engine
from sqlalchemy.engine import make_url
from sqlalchemy.exc import SQLAlchemyError

from app.core.config import get_settings

logger = logging.getLogger(__name__)

MODULE_FILE = "business_metrics.py"
# backend/app/services/metrics.py -> parents[3] is the repository root.
DEFAULT_MODULE_DIR = Path(__file__).resolve().parents[3] / "data-engineering"
CONNECT_TIMEOUT_SECONDS = 10
STATEMENT_TIMEOUT_MS = 30_000


class MetricsUnavailableError(Exception):
    """The metrics cannot be computed right now (maps to 503). Safe to show."""


@lru_cache
def _metrics_module() -> ModuleType:
    """Load business_metrics.py from its file, once.

    Loaded by path (not by adding the folder to sys.path), so nothing else in
    data-engineering/ can shadow a backend module.
    """
    folder = get_settings().metrics_module_dir or DEFAULT_MODULE_DIR
    path = folder / MODULE_FILE
    if not path.is_file():
        raise MetricsUnavailableError("The metrics module is not available on this server")
    spec = importlib.util.spec_from_file_location("business_metrics", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@lru_cache
def _warehouse_engine() -> Engine:
    """A read-only engine for the warehouse, always on the backend's psycopg 3 driver."""
    url = get_settings().warehouse_database_url
    if url is None:
        raise MetricsUnavailableError("The warehouse is not configured")
    # The ETL writes a postgresql+psycopg2 URL: keep host/db/user, use our own driver.
    url = make_url(url.get_secret_value()).set(drivername="postgresql+psycopg")
    return create_engine(
        url,
        pool_pre_ping=True,
        connect_args={
            "connect_timeout": CONNECT_TIMEOUT_SECONDS,
            "options": (
                "-c default_transaction_read_only=on "
                f"-c statement_timeout={STATEMENT_TIMEOUT_MS}"
            ),
        },
    )


def _read(sql: str) -> pd.DataFrame:
    try:
        with _warehouse_engine().connect() as conn:
            return pd.read_sql(sql, conn)
    except SQLAlchemyError as exc:
        logger.error("Warehouse query failed (%s)", type(exc).__name__)
        raise MetricsUnavailableError("The warehouse could not be read") from None


def _sales() -> pd.DataFrame:
    return _read(_metrics_module().WAREHOUSE_SALES_SQL)


def _feedback() -> pd.DataFrame:
    return _read(_metrics_module().WAREHOUSE_FEEDBACK_SQL)


def _inventory() -> pd.DataFrame:
    return _read(_metrics_module().WAREHOUSE_INVENTORY_SQL)


def daily_revenue(**filters: Any) -> dict:
    return _metrics_module().daily_revenue(_sales(), **filters)


def top_products(**filters: Any) -> dict:
    return _metrics_module().top_products(_sales(), **filters)


def satisfaction(**filters: Any) -> dict:
    return _metrics_module().customer_satisfaction(_feedback(), **filters)


def inventory_turnover(**filters: Any) -> dict:
    return _metrics_module().inventory_turnover(_sales(), _inventory(), **filters)


def regional_comparison(**filters: Any) -> dict:
    return _metrics_module().regional_comparison(_sales(), _feedback(), _inventory(), **filters)
