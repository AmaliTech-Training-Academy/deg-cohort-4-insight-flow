"""Fixtures for the data-engineering QA tests (tests/data_engineering: validation, ETL, metrics).

Run:  pytest tests/data_engineering

These tests read the warehouse database directly. Set its URL first (same variable as
David's Alembic setup), e.g. for the local warehouse on port 5435:

    WAREHOUSE_DATABASE_URL=postgresql+psycopg2://insightflow_wh:<password>@localhost:5435/insightflow_warehouse

Without it, every warehouse test is skipped.

The pipeline tests (etl/test_pipeline_run.py) also need a LOCAL stand-in staging database:

    STAGING_DATABASE_URL=postgresql+psycopg2://insightflow_wh:<password>@localhost:5435/insightflow_staging
"""
import json
import os
from pathlib import Path

import pytest

WAREHOUSE_DATABASE_URL = os.getenv("WAREHOUSE_URL") or os.getenv("WAREHOUSE_DATABASE_URL")  # WAREHOUSE_URL first: in CI, .env also sets WAREHOUSE_DATABASE_URL (the Docker-internal address)
if WAREHOUSE_DATABASE_URL:
    # David's etl package and Olivier's loader read WAREHOUSE_DATABASE_URL themselves.
    os.environ["WAREHOUSE_DATABASE_URL"] = WAREHOUSE_DATABASE_URL
MANIFEST = Path(__file__).parents[2] / "data-generator" / "expected" / "manifest.json"


@pytest.fixture(scope="session")
def engine():
    """SQLAlchemy engine for the warehouse. Skips if WAREHOUSE_DATABASE_URL is not set."""
    if not WAREHOUSE_DATABASE_URL:
        pytest.skip("WAREHOUSE_DATABASE_URL not set: no warehouse to test")
    from sqlalchemy import create_engine
    eng = create_engine(WAREHOUSE_DATABASE_URL)
    yield eng
    eng.dispose()


@pytest.fixture
def tx(engine):
    """A connection inside a transaction that is always rolled back.

    Tests can insert test rows freely; nothing stays in the warehouse.
    """
    with engine.connect() as conn:
        trans = conn.begin()
        yield conn
        trans.rollback()


@pytest.fixture(scope="session")
def manifest():
    """Prince's expected results (data-generator/expected/manifest.json)."""
    if not MANIFEST.exists():
        pytest.skip("data-generator/expected/manifest.json not found")
    return json.loads(MANIFEST.read_text())
