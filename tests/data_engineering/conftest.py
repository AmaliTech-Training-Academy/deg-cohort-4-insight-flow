"""Fixtures for the data-engineering QA tests (tests/data_engineering: validation, ETL, metrics).

Run:  pytest tests/data_engineering

These tests read the warehouse database directly. Its connection URL comes from
WAREHOUSE_URL (pending David: host, port, database name and user in Docker).
"""
import os

import pytest

WAREHOUSE_URL = os.getenv("WAREHOUSE_URL")


@pytest.fixture(scope="session")
def warehouse_url():
    """Skip warehouse tests until WAREHOUSE_URL is set."""
    if not WAREHOUSE_URL:
        pytest.skip("WAREHOUSE_URL not set (warehouse connection details pending David)")
    return WAREHOUSE_URL
