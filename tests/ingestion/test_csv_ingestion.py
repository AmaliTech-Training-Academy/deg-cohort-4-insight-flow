"""Card #40 - Ingestion tests: POS CSV source.

Rules tested come from Aline's doc, section "CSV upload rules":
- good rows go to staging, bad rows are rejected with a reason, the run still succeeds
- missing required column -> whole file rejected with 422
- not a valid CSV -> 422; file too large -> 413
- for a finished run, rows_read = rows_accepted + rows_rejected

PENDING: required CSV columns come from Prince's sample data generator.
The files in tests/data/ use the columns below; update them once Prince confirms:
    sale_id, sale_date, product_id, product_name, region, quantity, unit_price, amount
"""
import pytest

pytestmark = pytest.mark.ingestion


def assert_counts_add_up(run):
    assert run["rows_read"] == run["rows_accepted"] + run["rows_rejected"], run


def assert_rejected_cleanly(response, run):
    """The file must be refused: 422 at upload, or a failed run with a message."""
    if run is None:
        assert response.status_code == 422, response.text
        assert response.json().get("detail"), "422 should explain why"
    else:
        assert run["status"] == "failed", run
        assert run["error_message"], "a failed run must say why"


# ---------- valid data ----------

def test_ing01_valid_csv_is_fully_ingested(ingest_csv, data_file):
    response, run = ingest_csv(data_file("pos_sales_valid.csv"))

    assert response.status_code == 202
    assert run["status"] == "success"
    assert run["rows_read"] == 5
    assert run["rows_accepted"] == 5
    assert run["rows_rejected"] == 0
    assert not run["error_message"]


# ---------- whole file refused ----------

def test_ing02_header_only_csv_is_rejected(ingest_csv, data_file):
    response, run = ingest_csv(data_file("pos_sales_empty.csv"))
    assert_rejected_cleanly(response, run)


def test_ing03_completely_empty_file_is_rejected(ingest_csv, tmp_path):
    empty = tmp_path / "empty.csv"
    empty.write_bytes(b"")
    response, run = ingest_csv(empty)
    assert_rejected_cleanly(response, run)


def test_ing04_missing_required_column_rejects_whole_file(ingest_csv, data_file):
    response, run = ingest_csv(data_file("pos_sales_missing_column.csv"))

    assert response.status_code == 422, response.text
    assert "amount" in response.text.lower(), "the error should name the missing column"


def test_ing05_non_csv_file_returns_422(ingest_csv, data_file):
    response, run = ingest_csv(data_file("not_a_csv.txt"))
    assert response.status_code == 422, response.text


def test_ing06_binary_file_renamed_to_csv_returns_422(ingest_csv, tmp_path):
    fake = tmp_path / "photo.csv"
    fake.write_bytes(bytes(range(256)) * 20)
    response, run = ingest_csv(fake)
    assert response.status_code == 422, response.text


# PENDING (Aline): the 10 MB limit is proposed, not final.
MAX_UPLOAD_MB = 10


def test_ing07_oversized_file_returns_413(ingest_csv, data_file, tmp_path):
    header = data_file("pos_sales_valid.csv").read_text().splitlines()[0]
    row = "S{:07d},2026-10-01,P01,Rice 5kg,Kigali,2,5000,10000\n"
    big = tmp_path / "big.csv"
    with big.open("w") as f:
        f.write(header + "\n")
        i = 0
        while f.tell() < (MAX_UPLOAD_MB + 1) * 1024 * 1024:
            f.write(row.format(i))
            i += 1
    response, run = ingest_csv(big)
    assert response.status_code == 413, response.text


# ---------- bad rows rejected, run still succeeds ----------

def test_ing08_row_with_missing_value_is_rejected_others_accepted(ingest_csv, data_file):
    response, run = ingest_csv(data_file("pos_sales_missing_value.csv"))

    assert run["status"] == "success"
    assert run["rows_read"] == 3
    assert run["rows_accepted"] == 2
    assert run["rows_rejected"] == 1


def test_ing09_rows_with_bad_types_are_rejected(ingest_csv, data_file):
    # one row has quantity "three", one has sale_date "not-a-date"
    response, run = ingest_csv(data_file("pos_sales_bad_types.csv"))

    assert run["status"] == "success"
    assert run["rows_accepted"] == 1
    assert run["rows_rejected"] == 2


@pytest.mark.skip(reason="PENDING Prince: duplicate-row handling not agreed yet")
def test_ing10_duplicate_rows_are_handled(ingest_csv, data_file):
    response, run = ingest_csv(data_file("pos_sales_duplicates.csv"))
    assert run["status"] == "success"
    assert run["rows_accepted"] == 2  # expected if duplicates are dropped
    assert run["rows_rejected"] == 1


@pytest.mark.parametrize("filename", [
    "pos_sales_valid.csv",
    "pos_sales_missing_value.csv",
    "pos_sales_bad_types.csv",
])
def test_ing11_row_counts_add_up(ingest_csv, data_file, filename):
    response, run = ingest_csv(data_file(filename))
    assert run["status"] == "success"
    assert_counts_add_up(run)


# ---------- security ----------

def test_ing12_path_like_filename_is_harmless(ingest_csv, data_file):
    response, run = ingest_csv(data_file("pos_sales_valid.csv"), filename="../../etc/passwd.csv")

    assert response.status_code == 202
    assert run["status"] == "success"


@pytest.mark.skip(reason="PENDING Aline: exact formula-injection behaviour not confirmed")
def test_ing13_formula_injection_is_neutralised(ingest_csv, data_file, tmp_path):
    header = data_file("pos_sales_valid.csv").read_text().splitlines()[0]
    f = tmp_path / "formula.csv"
    f.write_text(header + "\nS0001,2026-10-01,P01,=HYPERLINK(\"http://evil\"),Kigali,2,5000,10000\n")
    response, run = ingest_csv(f)
    assert run["status"] == "success"
    # TODO: check the stored value is neutralised or the row is flagged


# ---------- run behaviour ----------

def test_ing14_second_run_while_first_is_running_returns_409(
        client, admin_headers, csv_source, data_file, tmp_path):
    from tests.conftest import upload_csv

    # a large-ish file so the first run is still pending/running
    header = data_file("pos_sales_valid.csv").read_text().splitlines()[0]
    f = tmp_path / "slow.csv"
    f.write_text(header + "\n" + "".join(
        f"S{i:07d},2026-10-01,P01,Rice 5kg,Kigali,2,5000,10000\n" for i in range(50_000)))

    first = upload_csv(client, admin_headers, csv_source, f)
    assert first.status_code == 202, first.text
    second = upload_csv(client, admin_headers, csv_source, data_file("pos_sales_valid.csv"))
    assert second.status_code == 409, second.text
