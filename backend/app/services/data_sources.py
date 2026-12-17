"""Admins manage the data sources (US-04): on/off here, addresses in source_addresses.

A run skips the sources that are off.
"""

import logging

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models import DataSource, User

logger = logging.getLogger(__name__)


def disabled_sources(db: Session) -> set[str]:
    """Names of the sources an admin turned off. A source without a row counts as on."""
    return set(db.scalars(select(DataSource.name).where(DataSource.enabled.is_(False))))


def source_row(db: Session, name: str) -> DataSource:
    """The source's settings row, made (all defaults) if this database has none yet."""
    row = db.get(DataSource, name)
    if row is None:
        row = DataSource(name=name)
        db.add(row)
    return row


def source_rows(db: Session) -> dict[str, DataSource]:
    """Every source's settings row, by name (a source without a row is missing)."""
    return {row.name: row for row in db.scalars(select(DataSource))}


def shown_address(row: DataSource) -> str | None:
    """The address an admin set in the dashboard, as admins see it. Never a secret."""
    if row.orders_api_url is not None:
        return row.orders_api_url
    if row.inventory_host is not None:
        return (
            f"{row.inventory_user}@{row.inventory_host}:{row.inventory_port}"
            f"/{row.inventory_database}"
        )
    return None


def source_settings(db: Session) -> dict[str, dict]:
    """Each source's switch and dashboard address, with who changed it last and when."""
    rows = db.execute(
        select(DataSource, User.email).outerjoin(User, DataSource.updated_by == User.id)
    ).all()
    return {
        source.name: {
            "enabled": source.enabled,
            "address": shown_address(source),
            "updated_at": source.updated_at,
            "updated_by": email,
        }
        for source, email in rows
    }


def set_enabled(db: Session, name: str, enabled: bool, admin: User) -> None:
    """Turn a source on or off, and record which admin did it.

    name must be one of the four source names (the route checks it). The next run
    reads the new value; a run already going keeps what it started with.
    """
    source = source_row(db, name)
    source.enabled = enabled
    source.updated_by = admin.id
    source.updated_at = func.now()
    db.commit()
    logger.info("Source %s turned %s by admin user %s", name, "on" if enabled else "off", admin.id)
