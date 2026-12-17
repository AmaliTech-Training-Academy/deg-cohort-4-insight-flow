"""Online orders feed (US-02): a JSON list of order objects, from the orders API or a file.

The API (ORDERS_API_URL) is the real source; the file (ORDERS_JSON_PATH) is a stand-in
for local work. Both get the same checks on the data they deliver: size, encoding,
JSON format, a list of objects, record count.
Values are returned as text exactly as received (numbers keep their original digits);
cleaning and rejecting records is Prince's validation step (staging contract).
"""

import json
from pathlib import Path
from urllib.parse import urlsplit

import httpx

from app.connectors.csv_connector import MAX_FILE_BYTES, MAX_ROWS

CONNECT_TIMEOUT_SECONDS = 10
TOTAL_TIMEOUT_SECONDS = 60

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
    """The orders data cannot be used; the run that reads it fails.

    The messages never contain the API's URL or token.
    """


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
    return parse_orders(path.read_bytes(), max_records)


def fetch_orders(
    url: str,
    token: str | None = None,
    max_bytes: int = MAX_FILE_BYTES,
    max_records: int = MAX_ROWS,
    transport: httpx.BaseTransport | None = None,
) -> list[RawOrder]:
    """GET the orders from the orders API and parse them like the file.

    The URL and token come from server configuration, never from a request.
    Redirects are not followed, the download stops as soon as it goes over
    max_bytes, and only a 200 JSON answer is accepted. `transport` is for checks
    that replace the network.
    """
    if urlsplit(url).scheme not in ("http", "https"):
        raise InvalidOrdersFileError("ORDERS_API_URL must be an http or https URL")
    headers = {"Accept": "application/json"}
    if token:
        headers["Authorization"] = f"Bearer {token}"
    timeout = httpx.Timeout(TOTAL_TIMEOUT_SECONDS, connect=CONNECT_TIMEOUT_SECONDS)
    try:
        with (
            httpx.Client(timeout=timeout, follow_redirects=False, transport=transport) as client,
            client.stream("GET", url, headers=headers) as response,
        ):
            if response.status_code != httpx.codes.OK:
                raise InvalidOrdersFileError(
                    f"The orders API answered with status {response.status_code}"
                )
            content_type = response.headers.get("content-type", "")
            if "json" not in content_type.lower():
                raise InvalidOrdersFileError("The orders API did not answer with JSON")
            chunks, size = [], 0
            for chunk in response.iter_bytes():
                size += len(chunk)
                if size > max_bytes:
                    limit_mb = max_bytes // (1024 * 1024)
                    raise InvalidOrdersFileError(
                        f"The orders API answer is larger than {limit_mb} MB"
                    )
                chunks.append(chunk)
    except httpx.HTTPError:
        raise InvalidOrdersFileError("The orders API could not be reached") from None
    return parse_orders(b"".join(chunks), max_records)


def parse_orders(data: bytes, max_records: int = MAX_ROWS) -> list[RawOrder]:
    """Check and parse the orders JSON into rows of raw text (shared by file and API)."""
    try:
        text = data.decode("utf-8-sig")
    except UnicodeDecodeError:
        raise InvalidOrdersFileError("The orders data is not UTF-8 text") from None
    try:
        # Keep numbers as their original text, so 49.90 is stored as "49.90", not "49.9".
        records = json.loads(text, parse_float=str, parse_int=str)
    except json.JSONDecodeError as exc:
        raise InvalidOrdersFileError(f"The orders data is not valid JSON: {exc.msg}") from None

    if not isinstance(records, list) or not all(isinstance(r, dict) for r in records):
        raise InvalidOrdersFileError("The orders data must be a JSON list of order objects")
    if len(records) > max_records:
        raise InvalidOrdersFileError(f"The orders data has more than {max_records} orders")

    rows = [{field: _as_text(record.get(field)) for field in ORDER_FIELDS} for record in records]
    if any("\x00" in value for row in rows for value in row.values() if value):
        raise InvalidOrdersFileError("The orders data contains NUL characters")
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
