"""Alembic environment: uses the app's settings and models."""

from logging.config import fileConfig

from alembic import context
from sqlalchemy import create_engine, pool

import app.models  # noqa: F401  (registers every model on Base.metadata)
from app.core.config import get_settings
from app.db.base import Base

config = context.config
if config.config_file_name is not None:
    fileConfig(config.config_file_name)

target_metadata = Base.metadata

# The URL comes from settings (env vars / .env), never from alembic.ini. Migrations
# change tables, so they use the owner (MIGRATION_DATABASE_URL) when it is set; the
# app itself connects with DATABASE_URL, which may be a limited user.
_settings = get_settings()
DATABASE_URL = (_settings.migration_database_url or _settings.database_url).get_secret_value()

# Our tables live in the default schema and in "staging"; ignore any other schema.
OUR_SCHEMAS = {None, "staging"}


def include_name(name: str | None, type_: str, parent_names: dict) -> bool:
    return name in OUR_SCHEMAS if type_ == "schema" else True


def run_migrations_offline() -> None:
    """Generate SQL without connecting (alembic upgrade --sql)."""
    context.configure(
        url=DATABASE_URL,
        target_metadata=target_metadata,
        include_schemas=True,
        include_name=include_name,
        literal_binds=True,
        dialect_opts={"paramstyle": "named"},
    )
    with context.begin_transaction():
        context.run_migrations()


def run_migrations_online() -> None:
    """Connect to the database and apply migrations."""
    engine = create_engine(DATABASE_URL, poolclass=pool.NullPool)
    with engine.connect() as connection:
        context.configure(
            connection=connection,
            target_metadata=target_metadata,
            include_schemas=True,
            include_name=include_name,
        )
        with context.begin_transaction():
            context.run_migrations()


if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()
