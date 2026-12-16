"""Online orders feed (US-02), read from a JSON file: a list of order objects.

Checks the FILE only: size, encoding, JSON format, a list of objects, record count.
Values are returned as text exactly as received (numbers keep their original digits);
cleaning and rejecting records is Prince's validation step (staging contract).
"""

import json
from pathlib import Path

from app.connectors.csv_connector import MAX_FILE_BYTES, MAX_ROWS

# The contract's raw_online_orders columns.
ORDER_FIELDS = (
    "order_id",
    "order_date",
    "product_code",
    "region_code",
    "customer_id",
    "quantity",
    "unit_price",
    "order_status",
)

RawOrder = dict[str, str | None]


class InvalidOrdersFileError(Exception):
    """The orders file cannot be used; the run that reads it fails."""


def read_orders(
    path: Path, max_bytes: int = MAX_FILE_BYTES, max_records: int = MAX_ROWS
) -> list[RawOrder]:
    """Read the orders file into rows of raw text keyed by the contract's columns.

    Missing fields become None and extra fields are ignored; nothing is converted
    or stripped. The path comes from server configuration, never from a request.
    """
    if not path.is_file():
        raise InvalidOrdersFileError("The orders file does not exist")
    if path.stat().st_size > max_bytes:
        limit_mb = max_bytes // (1024 * 1024)
        raise InvalidOrdersFileError(f"The orders file is larger than {limit_mb} MB")

    try:
        text = path.read_bytes().decode("utf-8-sig")
    except UnicodeDecodeError:
        raise InvalidOrdersFileError("The orders file is not UTF-8 text") from None
    try:
        # Keep numbers as their original text, so 49.90 is stored as "49.90", not "49.9".
        records = json.loads(text, parse_float=str, parse_int=str)
    except json.JSONDecodeError as exc:
        raise InvalidOrdersFileError(f"The orders file is not valid JSON: {exc.msg}") from None

    if not isinstance(records, list) or not all(isinstance(r, dict) for r in records):
        raise InvalidOrdersFileError("The orders file must be a JSON list of order objects")
    if len(records) > max_records:
        raise InvalidOrdersFileError(f"The orders file has more than {max_records} orders")

    rows = [{field: _as_text(record.get(field)) for field in ORDER_FIELDS} for record in records]
    if any("\x00" in value for row in rows for value in row.values() if value):
        raise InvalidOrdersFileError("The orders file contains NUL characters")
    return rows


def _as_text(value: object) -> str | None:
    """A JSON value as raw text: strings and numbers as received, null as None."""
    if value is None:
        return None
    if isinstance(value, str):
        return value
    if isinstance(value, bool):
        return "true" if value else "false"
    # A nested object or list is not a valid order field; it is kept as JSON text for
    # Prince's validation to reject (numbers inside it come out quoted).
    return json.dumps(value)
