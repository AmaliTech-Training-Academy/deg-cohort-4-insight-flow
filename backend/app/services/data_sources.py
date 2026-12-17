"""Admins turn data sources on and off (US-04). A run skips the sources that are off."""

import logging

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models import DataSource, User

logger = logging.getLogger(__name__)


def disabled_sources(db: Session) -> set[str]:
    """Names of the sources an admin turned off. A source without a row counts as on."""
    return set(db.scalars(select(DataSource.name).where(DataSource.enabled.is_(False))))


def source_settings(db: Session) -> dict[str, dict]:
    """Each source's switch, with the email of the admin who last changed it and when."""
    rows = db.execute(
        select(DataSource, User.email).outerjoin(User, DataSource.updated_by == User.id)
    ).all()
    return {
        source.name: {
            "enabled": source.enabled,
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
    source = db.get(DataSource, name)
    if source is None:  # a database set up before the table had its rows
        source = DataSource(name=name)
        db.add(source)
    source.enabled = enabled
    source.updated_by = admin.id
    source.updated_at = func.now()
    db.commit()
    logger.info("Source %s turned %s by admin user %s", name, "on" if enabled else "off", admin.id)
