"""Card #40 - Ingestion tests: POS CSV source.

Rules tested come from Aline's doc, section "CSV upload rules":
- good rows go to staging, bad rows are rejected with a reason, the run still succeeds
- missing required column -> whole file rejected with 422
- not a valid CSV -> 422; file too large -> 413
- duplicates follow Prince's rules (team decision): an exact duplicate is dropped,
  and is counted neither as accepted nor as rejected
  (rows_read = rows_accepted + rows_rejected + duplicates dropped)

CSV columns and the fix / reject / drop rules come from Prince's data generator
(PR #50: data-generator/files/sample_sales.csv and expected/injected_issues.csv):
    sale_id, date, product, region, quantity, unit_price, customer_id, total
"""
import json
from pathlib import Path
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
    assert "total" in response.text.lower(), "the error should name the missing column"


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
    row = "POS-{:07d},2026-10-01,Widget A,Rwanda-Kigali,2,40.00,1001,80.00\n"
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

def test_ing08_row_with_missing_product_is_rejected_others_accepted(ingest_csv, data_file):
    # Prince's rules: missing_product -> reject
    response, run = ingest_csv(data_file("pos_sales_missing_value.csv"))

    assert run["status"] == "success"
    assert run["rows_read"] == 3
    assert run["rows_accepted"] == 2
    assert run["rows_rejected"] == 1


def test_ing09_rows_with_bad_types_are_rejected(ingest_csv, data_file):
    # Prince's rules: non_numeric_quantity -> reject, unparseable_date -> reject
    response, run = ingest_csv(data_file("pos_sales_bad_types.csv"))

    assert run["status"] == "success"
    assert run["rows_accepted"] == 1
    assert run["rows_rejected"] == 2


def test_ing10_exact_duplicate_row_is_dropped_not_rejected(ingest_csv, data_file):
    # Prince's rules (team decision): exact_duplicate_row -> drop_duplicate,
    # counted separately, not as rejected
    response, run = ingest_csv(data_file("pos_sales_duplicates.csv"))
    assert run["status"] == "success"
    assert run["rows_read"] == 3
    assert run["rows_accepted"] == 2, "the duplicate copy must not be accepted"
    assert run["rows_rejected"] == 0, "a dropped duplicate is not a rejected row"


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
    f.write_text(header + "\nPOS-9001,2026-10-01,=HYPERLINK(\"http://evil\"),Rwanda-Kigali,2,40.00,1001,80.00\n")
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
        f"POS-{i:07d},2026-10-01,Widget A,Rwanda-Kigali,2,40.00,1001,80.00\n" for i in range(50_000)))

    first = upload_csv(client, admin_headers, csv_source, f)
    assert first.status_code == 202, first.text
    second = upload_csv(client, admin_headers, csv_source, data_file("pos_sales_valid.csv"))
    assert second.status_code == 409, second.text


# ---------- fixable rows (from Prince's injected issues) ----------

def test_ing21_fixable_rows_are_accepted_not_rejected(ingest_csv, data_file):
    # non_iso_date_format -> fix, untidy_product_name -> fix, missing_total -> fix
    response, run = ingest_csv(data_file("pos_sales_fixable.csv"))
    assert run["status"] == "success"
    assert run["rows_accepted"] == 3
    assert run["rows_rejected"] == 0


# ---------- Prince's full sample file ----------

DATA_GENERATOR = Path(__file__).parents[2] / "data-generator"
PRINCE_SALES = DATA_GENERATOR / "files" / "sample_sales.csv"
PRINCE_MANIFEST = DATA_GENERATOR / "expected" / "manifest.json"


def test_ing22_full_sample_sales_file_matches_manifest(ingest_csv):
    """Ingest Prince's full POS file; expected numbers are read from his manifest.json,
    so this test follows automatically if he regenerates the data."""
    if not (PRINCE_SALES.exists() and PRINCE_MANIFEST.exists()):
        pytest.skip("Waiting for Prince's data generator (PR #50) to be merged")
    expected = json.loads(PRINCE_MANIFEST.read_text())["sources"]["pos_csv"]

    response, run = ingest_csv(PRINCE_SALES)

    assert run["status"] == "success"
    assert run["rows_read"] == expected["rows_in_source"]
    assert run["rows_accepted"] == expected["expected_valid_rows"]
    assert run["rows_rejected"] == expected["expected_rejected"]
    dropped = run["rows_read"] - run["rows_accepted"] - run["rows_rejected"]
    assert dropped == expected["expected_duplicates_dropped"]
