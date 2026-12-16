"""Settings for the ETL pipeline: which databases to use and where the answer key is.

Every other module imports its settings from here, so a URL or a name is
written in exactly one place. URLs come from the repo's .env file (or real
environment variables); the defaults suit a local laptop.

Data flow (staging contract v1): the ETL reads ONLY the staging.clean_* rows
of one run_id (written by Prince's validate_run) and loads the warehouse.
"""
import os
from pathlib import Path

from dotenv import load_dotenv

# data-engineering/etl/config.py -> parents[2] is the repo root
REPO_ROOT = Path(__file__).resolve().parents[2]
load_dotenv(REPO_ROOT / ".env")  # does nothing if there is no .env file

# ---------- databases ----------
# Staging: the app database (postgres service), schema "staging" (contract: postgres-app).
STAGING_DATABASE_URL = os.getenv(
    "STAGING_DATABASE_URL",
    "postgresql+psycopg2://insightflow:insightflow_dev_password@localhost:5433/insightflow",
)
STAGING_SCHEMA = "staging"

# Warehouse: the star schema created by the Alembic migrations (same default as alembic/env.py).
WAREHOUSE_DATABASE_URL = os.getenv(
    "WAREHOUSE_DATABASE_URL",
    "postgresql+psycopg2://insightflow_wh:insightflow_wh_pass@localhost:5433/insightflow_warehouse",
)

# Redis: the queue the backend pushes run ids onto after ingestion (agreed with Aline).
REDIS_URL = os.getenv("REDIS_URL", "redis://localhost:6379/0")
ETL_QUEUE = "insightflow:etl:runs"

# ---------- contract names ----------
# Source names exactly as in the staging contract (stored in fact.source_name).
SOURCES = ("pos_csv", "orders_api", "inventory_db", "feedback_csv")

# The clean table the ETL reads for each source.
CLEAN_TABLES = {
    "pos_csv": "clean_pos_sales",
    "orders_api": "clean_online_orders",
    "inventory_db": "clean_inventory",
    "feedback_csv": "clean_feedback",
}

# ---------- answer key ----------
# Prince's expected totals (seed 42), used by the reconciliation test.
MANIFEST_JSON = REPO_ROOT / "data-generator" / "expected" / "manifest.json"
