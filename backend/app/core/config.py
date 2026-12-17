"""Application settings, loaded from environment variables."""

from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic import SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict

# backend/app/core/config.py -> parents[3] is the repository root, where .env lives.
# Inside Docker this file does not exist; compose passes the variables directly.
ROOT_ENV_FILE = Path(__file__).resolve().parents[3] / ".env"


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=ROOT_ENV_FILE, extra="ignore")

    environment: Literal["dev", "test", "prod"]
    # The app's database connection. With APP_DB_USER set, this should use that
    # limited user: it can read and change rows, but not create or drop tables.
    database_url: SecretStr
    # Migrations only: the database owner, who may change tables. Empty = DATABASE_URL.
    migration_database_url: SecretStr | None = None
    # The limited user the migrations create and grant row rights to. Both empty =
    # no limited user (the app keeps whatever DATABASE_URL says).
    app_db_user: str | None = None
    app_db_password: SecretStr | None = None
    jwt_secret: SecretStr
    access_token_minutes: int = 15
    refresh_token_days: int = 7
    cors_origins: list[str] = []
    # Host names the API answers to (Host header, port ignored). "backend" is the
    # Docker Compose service name. Production must list its real domain(s).
    allowed_hosts: list[str] = ["localhost", "127.0.0.1", "backend"]
    # Online orders feed (US-02), set by whoever runs the server, never by a request.
    # ORDERS_API_URL is the real source (http or https, answering a JSON list of
    # orders); ORDERS_API_TOKEN is sent as a Bearer token when the API needs one.
    # ORDERS_JSON_PATH is a file stand-in for local work, used when no API is set.
    # Both empty = orders are not ingested.
    orders_api_url: SecretStr | None = None
    orders_api_token: SecretStr | None = None
    orders_json_path: Path | None = None
    # Inventory source (inventory_db): the database holding the `inventory` table,
    # e.g. postgresql+psycopg://user:pass@data-postgres:5432/insightflow_data.
    # Empty = inventory is not ingested. A read-only database user is enough.
    inventory_database_url: SecretStr | None = None
    # Addresses an admin may set in the dashboard instead (US-04). Only these hosts
    # are accepted, so a secret is never sent to a server the operator did not
    # approve. Empty = the dashboard cannot change that address.
    orders_api_allowed_hosts: list[str] = []
    inventory_allowed_hosts: list[str] = []
    # Password for an inventory address set in the dashboard (host, port, database
    # and user come from the dashboard; the password only ever lives here).
    inventory_db_password: SecretStr | None = None
    # Redis, where finished ingestions are queued for the ETL worker (LPUSH of the
    # run id). Empty = runs are not queued: they stay "ingested" until queued by hand.
    redis_url: SecretStr | None = None
    # Warehouse (star schema) read by the /api/metrics endpoints. Any PostgreSQL URL:
    # the backend always connects with its own psycopg 3 driver, read-only. A
    # read-only database user is recommended. Empty = metrics answer 503.
    warehouse_database_url: SecretStr | None = None
    # Folder holding the analytics team's business_metrics.py. Empty = the repo's
    # data-engineering/ folder next to backend/ (how it runs locally).
    metrics_module_dir: Path | None = None


MIN_PROD_SECRET_LENGTH = 32
PLACEHOLDER_SECRETS = {"change-me", "changeme", "secret", "jwt-secret"}


def check_production_settings(settings: Settings) -> None:
    """Refuse to start in prod with a weak JWT secret: it would let anyone forge tokens.

    Raised as a plain RuntimeError, after loading, so the secret's value never
    appears in the error or the logs (pydantic errors print their input).
    """
    if settings.environment != "prod":
        return
    secret = settings.jwt_secret.get_secret_value()
    if len(secret) < MIN_PROD_SECRET_LENGTH or secret.lower() in PLACEHOLDER_SECRETS:
        raise RuntimeError(
            f"JWT_SECRET is too weak for production: use a random value of at least "
            f"{MIN_PROD_SECRET_LENGTH} characters"
        )
    if not settings.allowed_hosts or "*" in settings.allowed_hosts:
        raise RuntimeError("ALLOWED_HOSTS must list the real host names in production, not *")


@lru_cache
def get_settings() -> Settings:
    """Read the settings once and reuse them everywhere."""
    settings = Settings()
    check_production_settings(settings)
    return settings
