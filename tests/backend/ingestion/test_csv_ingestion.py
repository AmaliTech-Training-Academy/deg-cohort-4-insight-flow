"""Card #40 - ingestion tests (US-01, US-02, US-03, US-07, US-13).

Source: Aline's code on develop (backend/app/api/routes/ingestion.py,
connectors/csv_connector.py, services/ingestion.py) and her QA doc (16 Dec).

Two steps:
    upload  POST /api/ingestion/uploads/{pos_sales|feedback}  file checks only -> 201 / 413 / 422
    run     POST /api/ingestion/runs                         every row stored raw -> "ingested",
            then validated straight away (and loaded -> reconciled when the ETL worker runs)
Row problems (bad dates, missing values, duplicates) are NOT rejected here: every row is
stored raw, and Prince's validation rejects them later (card #41, VAL-01 to VAL-07).
"""
import json
from pathlib import Path

import pytest

from tests.backend.conftest import VALIDATED_OR_LATER, make_unique, upload

pytestmark = [pytest.mark.ingestion, pytest.mark.usefixtures("ingestion_api")]


# ---------- upload: file checks (US-01, US-03) ----------

def test_ing01_valid_pos_csv_is_saved_with_its_row_count(client, admin_headers, data_file):
    content = make_unique(data_file("pos_sales_valid.csv").read_bytes())
    r = upload(client, admin_headers, "pos_sales", content=content, filename="pos_sales_valid.csv")
    assert r.status_code == 201, r.text
    body = r.json()
    assert body["kind"] == "pos_sales" and body["row_count"] == 5
    assert body["upload_id"] and body["original_filename"] == "pos_sales_valid.csv"
    assert body["size_bytes"] == len(content)   # the size of the bytes actually sent


def test_ing02_header_only_csv_is_rejected(client, admin_headers, data_file):
    r = upload(client, admin_headers, "pos_sales", data_file("pos_sales_empty.csv"))
    assert r.status_code == 422
    assert r.json()["detail"], "the message must say why"


def test_ing03_completely_empty_file_is_rejected(client, admin_headers):
    r = upload(client, admin_headers, "pos_sales", content=b"", filename="empty.csv")
    assert r.status_code == 422


def test_ing04_missing_required_column_is_rejected_and_named(client, admin_headers, data_file):
    r = upload(client, admin_headers, "pos_sales", data_file("pos_sales_missing_column.csv"))
    assert r.status_code == 422
    assert "unit_price" in r.json()["detail"]


def test_ing05_non_csv_file_is_rejected(client, admin_headers, data_file):
    r = upload(client, admin_headers, "pos_sales", data_file("not_a_csv.txt"))
    assert r.status_code == 422


@pytest.mark.parametrize("content,why", [
    (b"sale_id,sale_date\x00,product_code\nS1,2026-10-01\x00,P001\n", "NUL bytes"),
    (bytes(range(128, 256)) * 10, "not UTF-8 text"),
])
def test_ing06_binary_file_renamed_to_csv_is_rejected(client, admin_headers, content, why):
    r = upload(client, admin_headers, "pos_sales", content=content, filename="photo.csv")
    assert r.status_code == 422, f"{why}: got {r.status_code}"


def test_ing07_file_over_10_mb_is_rejected(client, admin_headers):
    header = b"sale_id,sale_date,product_code,region_code,customer_id,quantity,unit_price\n"
    row = b"QA-S0000001,2026-10-01,P001,GH-ACC,9901,2,24.50\n"
    big = header + row * (10 * 1024 * 1024 // len(row) + 100)
    r = upload(client, admin_headers, "pos_sales", content=big, filename="big.csv")
    assert r.status_code == 413


def test_ing12_path_like_filename_is_harmless(client, admin_headers, data_file):
    r = upload(client, admin_headers, "pos_sales", data_file("pos_sales_valid.csv"),
               filename="../../etc/passwd.csv")
    assert r.status_code == 201, r.text


# ---------- the same file uploaded twice (Aline, 17 Dec: 409, nothing saved) ----------

def test_ing23_same_file_twice_is_refused(client, admin_headers, data_file, clean_slate):
    content = make_unique(data_file("pos_sales_valid.csv").read_bytes())
    first = upload(client, admin_headers, "pos_sales", content=content, filename="day1.csv")
    assert first.status_code == 201, first.text
    again = upload(client, admin_headers, "pos_sales", content=content, filename="day1.csv")
    assert again.status_code == 409, again.text
    assert "already uploaded" in again.json()["detail"]


def test_ing23b_same_content_under_another_name_is_refused(client, admin_headers, data_file, clean_slate):
    content = make_unique(data_file("pos_sales_valid.csv").read_bytes())
    assert upload(client, admin_headers, "pos_sales", content=content, filename="a.csv").status_code == 201
    r = upload(client, admin_headers, "pos_sales", content=content, filename="renamed.csv")
    assert r.status_code == 409, r.text


def test_ing23c_file_from_a_failed_run_can_be_uploaded_again(client, admin_headers, data_file,
                                                             clean_slate, run_once):
    content = make_unique(data_file("pos_sales_valid.csv").read_bytes())
    assert upload(client, admin_headers, "pos_sales", content=content, filename="b.csv").status_code == 201
    run = run_once()
    closed = client.post(f"/api/ingestion/runs/{run['run_id']}/fail", headers=admin_headers)
    if closed.status_code == 409:
        pytest.skip("the run finished before it could be closed, so it did not fail")
    r = upload(client, admin_headers, "pos_sales", content=content, filename="b.csv")
    assert r.status_code == 201, r.text


def test_ing21_columns_in_any_order_with_extra_columns_are_accepted(client, admin_headers, data_file):
    # Columns are matched by name; extra columns are ignored (Aline's CSV rules)
    r = upload(client, admin_headers, "pos_sales", data_file("pos_sales_reordered.csv"))
    assert r.status_code == 201, r.text
    assert r.json()["row_count"] == 2


def test_ing15_valid_feedback_csv_is_saved(client, admin_headers, data_file):
    r = upload(client, admin_headers, "feedback", data_file("feedback_valid.csv"))
    assert r.status_code == 201, r.text
    assert r.json()["kind"] == "feedback" and r.json()["row_count"] == 3


def test_ing15b_unknown_upload_kind_returns_404(client, admin_headers, data_file):
    r = upload(client, admin_headers, "inventory", data_file("pos_sales_valid.csv"))
    assert r.status_code == 404


def test_ing15c_pos_file_uploaded_as_feedback_is_rejected(client, admin_headers, data_file):
    r = upload(client, admin_headers, "feedback", data_file("pos_sales_valid.csv"))
    assert r.status_code == 422, "feedback columns are missing"


def test_ing16_user_cannot_upload(client, user_headers, data_file):
    r = upload(client, user_headers, "pos_sales", data_file("pos_sales_valid.csv"))
    assert r.status_code == 403


# ---------- run (US-07) ----------

def test_ing17_run_stores_every_uploaded_row_raw(client, admin_headers, data_file, clean_slate, run_once):
    upload(client, admin_headers, "pos_sales", data_file("pos_sales_valid.csv"))
    upload(client, admin_headers, "feedback", data_file("feedback_valid.csv"))
    run = run_once()
    assert run["status"] in VALIDATED_OR_LATER, run
    assert (run["pos_sales_rows"], run["feedback_rows"]) == (5, 3)


def test_ing17b_an_upload_is_used_by_one_run_only(client, admin_headers, data_file, clean_slate, run_once):
    upload(client, admin_headers, "pos_sales", data_file("pos_sales_valid.csv"))
    first = run_once()
    client.post(f"/api/ingestion/runs/{first['run_id']}/fail", headers=admin_headers)
    second = run_once()
    assert first["pos_sales_rows"] == 5
    assert second["pos_sales_rows"] == 0, "the same file must not be stored twice"


def test_ing14_second_run_while_one_is_active_returns_409(client, admin_headers, clean_slate):
    first = client.post("/api/ingestion/runs", headers=admin_headers)
    assert first.status_code == 202
    second = client.post("/api/ingestion/runs", headers=admin_headers)   # first is still active
    assert second.status_code == 409


def test_ing18_user_cannot_trigger_a_run(client, user_headers):
    assert client.post("/api/ingestion/runs", headers=user_headers).status_code == 403


def test_ing19_admin_can_close_an_active_run(client, admin_headers, clean_slate):
    run = client.post("/api/ingestion/runs", headers=admin_headers).json()   # still active
    r = client.post(f"/api/ingestion/runs/{run['run_id']}/fail", headers=admin_headers)
    assert r.status_code == 200, r.text
    assert r.json()["status"] == "failed" and r.json()["error_message"]
    again = client.post("/api/ingestion/runs", headers=admin_headers)
    assert again.status_code == 202, "a new run can start once the old one is closed"


# ---------- bad rows are stored raw, not rejected ----------

@pytest.mark.parametrize("filename", [
    "pos_sales_missing_value.csv",   # ING-08: missing product
    "pos_sales_bad_types.csv",       # ING-09: bad date, non-numeric quantity
    "pos_sales_duplicates.csv",      # ING-10: exact duplicate row
    "pos_sales_fixable.csv",         # non-ISO date, untidy codes
])
def test_ing08_to_10_bad_rows_are_stored_raw(client, admin_headers, data_file, clean_slate,
                                             run_once, filename):
    r = upload(client, admin_headers, "pos_sales", data_file(filename))
    assert r.status_code == 201, f"row problems must not block the upload: {r.text}"
    assert r.json()["row_count"] == 3
    run = run_once()
    assert run["status"] in VALIDATED_OR_LATER and run["pos_sales_rows"] == 3


# ---------- other sources: online orders (US-02) and inventory ----------
# Both are switched on in the SERVER's settings, not by the test (Aline, 17 Dec):
#   ORDERS_JSON_PATH=/data/online_orders.json   (do not also set ORDERS_API_URL: the API wins)
#   INVENTORY_DATABASE_URL=<the data-postgres database>
# Expected row counts come from Prince's manifest (raw_rows): orders 192, inventory 211.

MANIFEST = Path(__file__).parents[3] / "data-generator" / "expected" / "manifest.json"


def raw_rows(source):
    if not MANIFEST.exists():
        pytest.skip("data-generator/expected/manifest.json not found")
    return json.loads(MANIFEST.read_text())["sources"][source]["raw_rows"]


def test_ing20_online_orders_are_ingested(client, admin_headers, clean_slate, run_once):
    run = run_once()
    if run["online_orders_rows"] is None:
        pytest.skip("No orders source on this server (set ORDERS_JSON_PATH)")
    assert run["status"] in VALIDATED_OR_LATER, run
    assert run["online_orders_rows"] == raw_rows("orders_api")


def test_ing22_inventory_is_ingested(client, admin_headers, clean_slate, run_once):
    run = run_once()
    if run["inventory_rows"] is None:
        pytest.skip("No inventory source on this server (set INVENTORY_DATABASE_URL)")
    assert run["status"] in VALIDATED_OR_LATER, run
    assert run["inventory_rows"] == raw_rows("inventory_db")
