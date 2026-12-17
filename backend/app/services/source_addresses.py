"""Addresses an admin sets in the dashboard for the orders feed and the inventory database (US-04).

Only hosts on the server's allowed lists are accepted, so the orders token and the
inventory password (both only in .env) are never sent to a server the operator did
not approve. A new address is tried with those secrets before it is saved; the run
checks it again, so taking a host off the list stops it at once.
"""

import logging
import re
from urllib.parse import urlsplit, urlunsplit

from pydantic import SecretStr
from sqlalchemy import URL, func
from sqlalchemy.orm import Session

from app.connectors.inventory_connector import InventorySourceError, read_inventory
from app.connectors.orders_json_connector import InvalidOrdersFileError, fetch_orders
from app.core.config import Settings, get_settings
from app.models import DataSource, RawInventory, RawOnlineOrder, User
from app.services.data_sources import source_row

logger = logging.getLogger(__name__)

ORDERS = RawOnlineOrder.SOURCE_NAME
INVENTORY = RawInventory.SOURCE_NAME
MAX_URL_LENGTH = 2048
# PostgreSQL names: a letter or _, then letters, digits or _ (at most 63).
DB_NAME = re.compile(r"[A-Za-z_][A-Za-z0-9_]{0,62}")


class AddressRejectedError(Exception):
    """The address is not allowed or does not work. The message is safe to show."""


def check_orders_url(url: str, allowed_hosts: list[str]) -> str:
    """The orders address, cleaned up, if it is allowed. Raises AddressRejectedError."""
    allowed = {host.lower() for host in allowed_hosts}
    if not allowed:
        raise AddressRejectedError("This server does not allow changing the orders address")
    if len(url) > MAX_URL_LENGTH or any(ord(char) <= 32 for char in url):
        raise AddressRejectedError("The address is too long or contains spaces")
    parts = urlsplit(url)
    if parts.scheme != "https":
        raise AddressRejectedError("The address must start with https://")
    if parts.username is not None or parts.password is not None:
        raise AddressRejectedError("The address must not contain a user name or password")
    try:
        port = parts.port
    except ValueError:
        raise AddressRejectedError("The address has an invalid port") from None
    if port not in (None, 443):
        raise AddressRejectedError("The address must use the standard https port")
    host = (parts.hostname or "").lower()
    if host not in allowed:
        raise AddressRejectedError("This host is not on the server's allowed list")
    if parts.fragment:
        raise AddressRejectedError("The address must not contain a # part")
    return urlunsplit(("https", host, parts.path, parts.query, ""))


def inventory_url(
    host: str, port: int, database: str, user: str, settings: Settings
) -> URL:
    """The inventory address with the .env password, if allowed. Raises AddressRejectedError."""
    allowed = {name.lower() for name in settings.inventory_allowed_hosts}
    if not allowed:
        raise AddressRejectedError("This server does not allow changing the inventory address")
    if host.lower() not in allowed:
        raise AddressRejectedError("This host is not on the server's allowed list")
    if not 1 <= port <= 65535:
        raise AddressRejectedError("The port must be between 1 and 65535")
    if not DB_NAME.fullmatch(database) or not DB_NAME.fullmatch(user):
        raise AddressRejectedError(
            "Database and user names may only use letters, digits and _"
        )
    if settings.inventory_db_password is None:
        raise AddressRejectedError("This server has no password set for the inventory database")
    return URL.create(
        "postgresql+psycopg",
        username=user,
        password=settings.inventory_db_password.get_secret_value(),
        host=host.lower(),
        port=port,
        database=database,
    )


def _token(settings: Settings) -> str | None:
    token: SecretStr | None = settings.orders_api_token
    return token.get_secret_value() if token is not None else None


def orders_address(row: DataSource | None, settings: Settings) -> str | None:
    """The orders API address a run uses: the dashboard's (checked again), else .env's."""
    if row is not None and row.orders_api_url is not None:
        return check_orders_url(row.orders_api_url, settings.orders_api_allowed_hosts)
    if settings.orders_api_url is not None:
        return settings.orders_api_url.get_secret_value()
    return None


def inventory_address(row: DataSource | None, settings: Settings) -> str | URL | None:
    """The inventory address a run uses: the dashboard's (checked again), else .env's."""
    if row is not None and row.inventory_host is not None:
        return inventory_url(
            row.inventory_host, row.inventory_port, row.inventory_database,
            row.inventory_user, settings,
        )
    if settings.inventory_database_url is not None:
        return settings.inventory_database_url.get_secret_value()
    return None


def _save(db: Session, row: DataSource, admin: User, what: str) -> None:
    row.updated_by = admin.id
    row.updated_at = func.now()
    db.commit()
    logger.info("Source %s address %s by admin user %s", row.name, what, admin.id)


def set_orders_address(db: Session, url: str, admin: User) -> None:
    """Check the address, fetch the orders from it once, and only then save it."""
    settings = get_settings()
    checked = check_orders_url(url, settings.orders_api_allowed_hosts)
    try:
        fetch_orders(checked, _token(settings))
    except InvalidOrdersFileError as exc:
        raise AddressRejectedError(f"Not saved: {exc}") from None
    row = source_row(db, ORDERS)
    row.orders_api_url = checked
    _save(db, row, admin, "changed")


def set_inventory_address(
    db: Session, host: str, port: int, database: str, user: str, admin: User
) -> None:
    """Check the address, read the inventory table from it once, and only then save it."""
    url = inventory_url(host, port, database, user, get_settings())
    try:
        read_inventory(url)
    except InventorySourceError as exc:
        raise AddressRejectedError(f"Not saved: {exc}") from None
    row = source_row(db, INVENTORY)
    row.inventory_host, row.inventory_port = host.lower(), port
    row.inventory_database, row.inventory_user = database, user
    _save(db, row, admin, "changed")


def clear_address(db: Session, name: str, admin: User) -> None:
    """Forget the dashboard address: runs use the server's .env address again."""
    row = source_row(db, name)
    row.orders_api_url = None
    row.inventory_host = row.inventory_port = None
    row.inventory_database = row.inventory_user = None
    _save(db, row, admin, "reset to the server settings")
