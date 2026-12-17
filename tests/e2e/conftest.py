"""Fixtures for the end-to-end tests: the backend API fixtures plus the warehouse."""
import os

import pytest

# Reuse the backend QA fixtures (API client, logins, upload helpers).
from tests.backend.conftest import (  # noqa: F401
    admin_headers, client, ingestion_api, user_headers,
)

WAREHOUSE_DATABASE_URL = os.getenv("WAREHOUSE_URL") or os.getenv("WAREHOUSE_DATABASE_URL")  # WAREHOUSE_URL first: in CI, .env also sets WAREHOUSE_DATABASE_URL (the Docker-internal address)


@pytest.fixture(scope="session")
def warehouse():
    """The warehouse, or skip the warehouse checks when WAREHOUSE_DATABASE_URL is not set."""
    if not WAREHOUSE_DATABASE_URL:
        pytest.skip("WAREHOUSE_DATABASE_URL not set: warehouse checks skipped")
    from sqlalchemy import create_engine
    engine = create_engine(WAREHOUSE_DATABASE_URL)
    yield engine
    engine.dispose()
