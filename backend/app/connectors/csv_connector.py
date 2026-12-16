"""CSV file checks for ingestion (POS sales and feedback uploads).

Checks the FILE only: name, size, encoding, CSV format, required columns and row count.
Row values are returned exactly as received, as text: cleaning and rejecting rows is
Prince's validation step (staging contract).
"""

import csv
import io
from typing import BinaryIO

MAX_FILE_BYTES = 10 * 1024 * 1024  # 10 MB
MAX_ROWS = 100_000
CHUNK_BYTES = 64 * 1024

# Required columns per upload kind, as in the staging contract's raw tables.
CSV_COLUMNS: dict[str, tuple[str, ...]] = {
    "pos_sales": ("sale_id", "sale_date", "product_code", "region_code", "customer_id",
                  "quantity", "unit_price"),
    "feedback": ("feedback_id", "feedback_date", "customer_id", "product_code", "rating",
                 "channel", "comment"),
}

RawRow = dict[str, str | None]


class InvalidCsvError(Exception):
    """The upload is not a usable CSV file (maps to 422)."""


class FileTooLargeError(Exception):
    """The upload is over the size limit (maps to 413)."""


def check_filename(filename: str | None) -> None:
    """Only `.csv` files. The name is checked, never used as a path."""
    if not filename or not filename.lower().endswith(".csv"):
        raise InvalidCsvError("Only .csv files are accepted")


def read_limited(stream: BinaryIO, max_bytes: int = MAX_FILE_BYTES) -> bytes:
    """Read the upload in chunks and stop as soon as it goes over max_bytes."""
    chunks: list[bytes] = []
    total = 0
    while chunk := stream.read(CHUNK_BYTES):
        total += len(chunk)
        if total > max_bytes:
            raise FileTooLargeError(f"File is larger than {max_bytes // (1024 * 1024)} MB")
        chunks.append(chunk)
    return b"".join(chunks)


def parse_csv(content: bytes, kind: str, max_rows: int = MAX_ROWS) -> list[RawRow]:
    """Parse a CSV upload into rows of raw text, keyed by the contract's column names.

    Columns are matched by name (any order); extra columns are ignored; a short row gets
    None for its missing values; values are never stripped or converted.
    """
    columns = CSV_COLUMNS[kind]
    try:
        text = content.decode("utf-8-sig")  # -sig drops the byte order mark Excel adds
    except UnicodeDecodeError:
        raise InvalidCsvError("The file is not UTF-8 text") from None
    # A NUL character never appears in a real CSV (it means a binary file), and
    # PostgreSQL TEXT columns refuse it, so stop here with a clear 422.
    if "\x00" in text:
        raise InvalidCsvError("The file is not a text CSV file")

    try:
        lines = (row for row in csv.reader(io.StringIO(text, newline="")) if row)
        header = next(lines, None)
        if header is None:
            raise InvalidCsvError("The file is empty")
        position = _column_positions([name.strip() for name in header], columns)

        rows: list[RawRow] = []
        for values in lines:
            if len(rows) == max_rows:
                raise InvalidCsvError(f"The file has more than {max_rows} rows")
            rows.append(
                {name: values[i] if i < len(values) else None for name, i in position.items()}
            )
    except csv.Error as exc:
        raise InvalidCsvError(f"The file is not valid CSV: {exc}") from None

    if not rows:
        raise InvalidCsvError("The file has a header but no data rows")
    return rows


def _column_positions(header: list[str], columns: tuple[str, ...]) -> dict[str, int]:
    missing = [name for name in columns if name not in header]
    if missing:
        raise InvalidCsvError(f"Missing required columns: {', '.join(missing)}")
    repeated = [name for name in columns if header.count(name) > 1]
    if repeated:
        raise InvalidCsvError(f"Repeated columns: {', '.join(repeated)}")
    return {name: header.index(name) for name in columns}
