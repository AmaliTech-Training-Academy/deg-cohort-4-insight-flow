import io
from pathlib import Path

import pytest

from app.connectors.csv_connector import (
    CSV_COLUMNS,
    FileTooLargeError,
    InvalidCsvError,
    check_filename,
    parse_csv,
    read_limited,
)

SAMPLE_FILES = Path(__file__).resolve().parents[2] / "data-generator" / "files"
POS_HEADER = "sale_id,sale_date,product_code,region_code,customer_id,quantity,unit_price"


def pos_csv(*rows: str, header: str = POS_HEADER) -> bytes:
    return "\n".join([header, *rows]).encode()


# --- contract columns ---


def test_columns_follow_the_staging_contract() -> None:
    assert CSV_COLUMNS == {
        "pos_sales": ("sale_id", "sale_date", "product_code", "region_code", "customer_id",
                      "quantity", "unit_price"),
        "feedback": ("feedback_id", "feedback_date", "customer_id", "product_code", "rating",
                     "channel", "comment"),
    }


# --- Prince's generated files ---


@pytest.mark.parametrize(("kind", "rows"), [("pos_sales", 343), ("feedback", 223)])
def test_generated_sample_files_parse(kind: str, rows: int) -> None:
    content = (SAMPLE_FILES / f"{kind}.csv").read_bytes()

    parsed = parse_csv(content, kind)

    assert len(parsed) == rows
    assert list(parsed[0]) == list(CSV_COLUMNS[kind])


# --- filename ---


@pytest.mark.parametrize("name", ["sales.csv", "SALES.CSV", "pos sales (1).csv"])
def test_csv_filenames_are_accepted(name: str) -> None:
    check_filename(name)


@pytest.mark.parametrize("name", ["sales.xlsx", "sales.csv.exe", "sales", "", None])
def test_other_filenames_are_rejected(name: str | None) -> None:
    with pytest.raises(InvalidCsvError):
        check_filename(name)


# --- size ---


def test_small_file_is_read_whole() -> None:
    assert read_limited(io.BytesIO(b"abc"), max_bytes=3) == b"abc"


def test_file_over_the_limit_is_refused() -> None:
    with pytest.raises(FileTooLargeError):
        read_limited(io.BytesIO(b"x" * 11), max_bytes=10)


def test_reading_stops_soon_after_the_limit() -> None:
    stream = io.BytesIO(b"x" * 10_000_000)

    with pytest.raises(FileTooLargeError):
        read_limited(stream, max_bytes=1000)

    assert stream.tell() < 200_000  # did not read the whole 10 MB


# --- content ---


def test_values_are_kept_exactly_as_received() -> None:
    row = "S000123,18/10/2026,  p003 ,,abc,three,=1+1"

    parsed = parse_csv(pos_csv(row), "pos_sales")

    assert parsed == [{
        "sale_id": "S000123", "sale_date": "18/10/2026", "product_code": "  p003 ",
        "region_code": "", "customer_id": "abc", "quantity": "three", "unit_price": "=1+1",
    }]


def test_columns_in_another_order_are_matched_by_name() -> None:
    header = "unit_price,quantity,customer_id,region_code,product_code,sale_date,sale_id"

    parsed = parse_csv(pos_csv("9.99,2,1001,GH-ACC,P001,2026-11-02,S1", header=header), "pos_sales")

    assert parsed[0]["sale_id"] == "S1"
    assert parsed[0]["unit_price"] == "9.99"


def test_extra_columns_are_ignored() -> None:
    parsed = parse_csv(pos_csv("S1,2026-11-02,P001,GH-ACC,1001,2,9.99,x", header=POS_HEADER + ",note"), "pos_sales")

    assert "note" not in parsed[0]


def test_short_row_is_kept_with_missing_values() -> None:
    parsed = parse_csv(pos_csv("S1,2026-11-02"), "pos_sales")

    assert parsed[0]["sale_id"] == "S1"
    assert parsed[0]["unit_price"] is None


def test_duplicate_rows_are_kept() -> None:
    row = "S1,2026-11-02,P001,GH-ACC,1001,2,9.99"

    assert len(parse_csv(pos_csv(row, row), "pos_sales")) == 2


def test_blank_lines_and_windows_line_endings_are_handled() -> None:
    content = (POS_HEADER + "\r\nS1,2026-11-02,P001,GH-ACC,1001,2,9.99\r\n\r\n").encode()

    assert len(parse_csv(content, "pos_sales")) == 1


def test_byte_order_mark_from_excel_is_ignored() -> None:
    content = "﻿".encode() + pos_csv("S1,2026-11-02,P001,GH-ACC,1001,2,9.99")

    assert parse_csv(content, "pos_sales")[0]["sale_id"] == "S1"


def test_missing_required_column_is_named_in_the_error() -> None:
    header = POS_HEADER.replace(",unit_price", "")

    with pytest.raises(InvalidCsvError, match="unit_price"):
        parse_csv(pos_csv("S1,2026-11-02,P001,GH-ACC,1001,2", header=header), "pos_sales")


def test_feedback_file_uploaded_as_pos_sales_is_refused() -> None:
    content = (SAMPLE_FILES / "feedback.csv").read_bytes()

    with pytest.raises(InvalidCsvError, match="sale_id"):
        parse_csv(content, "pos_sales")


@pytest.mark.parametrize(
    "content",
    [
        pytest.param(b"", id="empty"),
        pytest.param(b"\n\n", id="blank-lines-only"),
        pytest.param(POS_HEADER.encode(), id="header-only"),
        pytest.param(b"\xff\xfe\x00binary", id="not-utf8"),
        pytest.param(b"%PDF-1.7\n\x00\x01", id="pdf"),
    ],
)
def test_unusable_files_are_refused(content: bytes) -> None:
    with pytest.raises(InvalidCsvError):
        parse_csv(content, "pos_sales")


def test_too_many_rows_are_refused() -> None:
    rows = ["S1,2026-11-02,P001,GH-ACC,1001,2,9.99"] * 4

    with pytest.raises(InvalidCsvError, match="rows"):
        parse_csv(pos_csv(*rows), "pos_sales", max_rows=3)


def test_unknown_kind_is_a_programming_error() -> None:
    with pytest.raises(KeyError):
        parse_csv(pos_csv(), "inventory")


def test_repeated_required_column_is_refused() -> None:
    header = POS_HEADER + ",sale_id"

    with pytest.raises(InvalidCsvError, match="Repeated columns: sale_id"):
        parse_csv(pos_csv("S1,2026-11-02,P001,GH-ACC,1001,2,9.99,S2", header=header), "pos_sales")
