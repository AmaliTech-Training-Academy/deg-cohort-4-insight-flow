"""create limited app database user

The app connects as a limited user (APP_DB_USER): it may read, add, change and
delete rows, but never create, change or drop tables. Migrations keep running as
the database owner (MIGRATION_DATABASE_URL). Tables added by later migrations get
the same row rights automatically (default privileges).

The user name and password come from the environment (.env), never from this
file. Without APP_DB_USER this migration changes nothing.

The migrating user needs the right to create roles (the Docker owner has it).

Revision ID: 02e132348535
Revises: aff3c3fd1368
Create Date: 2026-12-17 19:37:53.441944

"""
import re
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

from app.core.config import get_settings


# revision identifiers, used by Alembic.
revision: str = '02e132348535'
down_revision: Union[str, Sequence[str], None] = 'aff3c3fd1368'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

SCHEMAS = ("public", "staging")
ROLE_NAME = re.compile(r"[a-z_][a-z0-9_]{0,62}")


def _app_user() -> str | None:
    """The limited user's name from settings, checked so it is safe in SQL."""
    name = get_settings().app_db_user
    if not name:
        return None
    if not ROLE_NAME.fullmatch(name):
        raise ValueError("APP_DB_USER may only use lowercase letters, digits and _")
    return name


def _role_exists(name: str) -> bool:
    found = op.get_bind().execute(
        sa.text("SELECT 1 FROM pg_roles WHERE rolname = :name"), {"name": name}
    ).first()
    return found is not None


def _run(template: str, *values: str) -> None:
    """Fill the template with Postgres' format() (%I names, %L values), then run it.

    DDL cannot take bound parameters, so format() quotes the values safely in the
    database. A failure is re-raised without the statement or its values: they may
    hold the password, and the error would print them.
    """
    params = {f"v{i}": value for i, value in enumerate(values)}
    args = "".join(f", CAST(:v{i} AS text)" for i in range(len(values)))
    conn = op.get_bind()
    try:
        statement = conn.execute(
            sa.text(f"SELECT format(CAST(:template AS text){args})"),
            {"template": template, **params},
        ).scalar_one()
        conn.exec_driver_sql(statement)
    except sa.exc.DBAPIError as error:
        reason = type(error.orig).__name__ if error.orig else "database error"
        raise RuntimeError(f"Setting up the app database user failed ({reason})") from None


def upgrade() -> None:
    """Upgrade schema."""
    user = _app_user()
    if user is None:
        return
    password = get_settings().app_db_password
    if password is None:
        raise ValueError("APP_DB_USER is set but APP_DB_PASSWORD is empty")

    verb = "ALTER" if _role_exists(user) else "CREATE"
    _run(
        f"{verb} ROLE %I WITH LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE PASSWORD %L",
        user, password.get_secret_value(),
    )
    database = op.get_bind().execute(sa.text("SELECT current_database()")).scalar_one()
    _run("GRANT CONNECT ON DATABASE %I TO %I", database, user)
    for schema in SCHEMAS:
        _run("GRANT USAGE ON SCHEMA %I TO %I", schema, user)
        _run("GRANT SELECT, INSERT, UPDATE, DELETE ON ALL TABLES IN SCHEMA %I TO %I", schema, user)
        _run("GRANT USAGE, SELECT ON ALL SEQUENCES IN SCHEMA %I TO %I", schema, user)
        # Tables and sequences that later migrations create get the same rights.
        _run(
            "ALTER DEFAULT PRIVILEGES IN SCHEMA %I"
            " GRANT SELECT, INSERT, UPDATE, DELETE ON TABLES TO %I",
            schema, user,
        )
        _run("ALTER DEFAULT PRIVILEGES IN SCHEMA %I GRANT USAGE, SELECT ON SEQUENCES TO %I", schema, user)
    # Only migrations touch the migration history.
    _run("REVOKE ALL ON TABLE public.alembic_version FROM %I", user)


def downgrade() -> None:
    """Downgrade schema."""
    user = _app_user()
    if user is None or not _role_exists(user):
        return
    for schema in SCHEMAS:
        _run("ALTER DEFAULT PRIVILEGES IN SCHEMA %I REVOKE ALL ON TABLES FROM %I", schema, user)
        _run("ALTER DEFAULT PRIVILEGES IN SCHEMA %I REVOKE ALL ON SEQUENCES FROM %I", schema, user)
        _run("REVOKE ALL ON ALL TABLES IN SCHEMA %I FROM %I", schema, user)
        _run("REVOKE ALL ON ALL SEQUENCES IN SCHEMA %I FROM %I", schema, user)
        _run("REVOKE USAGE ON SCHEMA %I FROM %I", schema, user)
    database = op.get_bind().execute(sa.text("SELECT current_database()")).scalar_one()
    _run("REVOKE CONNECT ON DATABASE %I FROM %I", database, user)
    _run("DROP ROLE %I", user)
