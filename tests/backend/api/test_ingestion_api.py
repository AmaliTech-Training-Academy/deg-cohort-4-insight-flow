"""Card #42 - API tests: ingestion endpoints (sources and runs).

Source: user stories US-04, US-07, US-13 (PO, 16 Dec) and Aline's backend code.
All tests skip until the ingestion API is built (see the ingestion_api fixture).
"""
import time

import pytest

from tests.backend.conftest import upload_csv, wait_for_run

pytestmark = [pytest.mark.api, pytest.mark.usefixtures("ingestion_api")]

UNKNOWN_ID = 999999


@pytest.fixture
def new_source(client, admin_headers):
    """Register a CSV source as admin and return its JSON."""
    # TODO(pending Aline): exact config fields per source type
    r = client.post("/api/ingestion/sources", headers=admin_headers,
                    json={"name": f"qa-api-{time.time_ns()}", "type": "csv", "config": {}})
    assert r.status_code == 201, r.text
    return r.json()


# ---------- 401: every protected endpoint needs a token ----------

@pytest.mark.parametrize("method,path", [
    ("GET", "/api/auth/me"),
    ("GET", "/api/ingestion/sources"),
    ("POST", "/api/ingestion/sources"),
    ("POST", f"/api/ingestion/sources/{UNKNOWN_ID}/runs"),
    ("GET", f"/api/ingestion/runs/{UNKNOWN_ID}"),
    ("GET", "/api/ingestion/runs?source_id=1"),
])
def test_api20_protected_endpoints_return_401_without_token(client, method, path):
    r = client.request(method, path)
    assert r.status_code == 401, f"{method} {path} gave {r.status_code}"


# ---------- roles: USER vs ADMIN ----------

def test_api21_user_cannot_register_a_source(client, user_headers):
    r = client.post("/api/ingestion/sources", headers=user_headers,
                    json={"name": "qa-user-try", "type": "csv", "config": {}})
    assert r.status_code == 403


def test_api22_user_cannot_trigger_a_run(client, user_headers, new_source, data_file):
    r = upload_csv(client, user_headers, new_source["id"], data_file("pos_sales_valid.csv"))
    assert r.status_code == 403


def test_api23_user_cannot_view_source_configurations(client, user_headers, new_source):
    # US-04: only ADMIN can view and change source configurations
    assert client.get("/api/ingestion/sources", headers=user_headers).status_code == 403


def test_api23b_user_cannot_view_run_history(client, user_headers, new_source):
    # Aline's doc (16 Dec): run status and run history are ADMIN-only
    r = client.get(f"/api/ingestion/runs?source_id={new_source['id']}", headers=user_headers)
    assert r.status_code == 403


# ---------- sources ----------

def test_api24_admin_can_register_a_source(new_source):
    assert new_source["id"]
    assert new_source["type"] == "csv"


def test_api25_unknown_source_type_returns_422(client, admin_headers):
    r = client.post("/api/ingestion/sources", headers=admin_headers,
                    json={"name": "qa-bad-type", "type": "ftp", "config": {}})
    assert r.status_code == 422


def test_api26_secrets_are_never_returned(client, admin_headers):
    secret = "qa-secret-should-not-appear"
    # TODO(pending Aline): exact config fields for an api source
    r = client.post("/api/ingestion/sources", headers=admin_headers,
                    json={"name": f"qa-api-src-{time.time_ns()}", "type": "api",
                          "config": {"url": "https://example.com/orders", "api_key": secret}})
    if r.status_code == 422:
        pytest.skip("PENDING Aline: api source config fields differ from the guess")
    assert r.status_code == 201, r.text
    assert secret not in r.text
    listing = client.get("/api/ingestion/sources", headers=admin_headers)
    assert secret not in listing.text


# ---------- runs ----------

def test_api27_trigger_run_for_unknown_source_returns_404(client, admin_headers, data_file):
    r = upload_csv(client, admin_headers, UNKNOWN_ID, data_file("pos_sales_valid.csv"))
    assert r.status_code == 404


def test_api28_unknown_run_returns_404(client, admin_headers):
    r = client.get(f"/api/ingestion/runs/{UNKNOWN_ID}", headers=admin_headers)
    assert r.status_code == 404


def test_api29_invalid_source_id_in_run_history_returns_422(client, admin_headers):
    r = client.get("/api/ingestion/runs?source_id=abc", headers=admin_headers)
    assert r.status_code == 422


def test_api30_run_status_has_all_documented_fields(client, admin_headers, new_source, data_file):
    r = upload_csv(client, admin_headers, new_source["id"], data_file("pos_sales_valid.csv"))
    assert r.status_code == 202, r.text
    run = wait_for_run(client, admin_headers, r.json()["run_id"])
    expected = {"id", "source_id", "status", "triggered_by", "started_at", "finished_at",
                "rows_read", "rows_accepted", "rows_rejected", "error_message"}
    assert expected <= run.keys(), f"missing: {expected - run.keys()}"


def test_api31_run_history_is_newest_first(client, admin_headers, new_source, data_file):
    run_ids = []
    for _ in range(2):
        r = upload_csv(client, admin_headers, new_source["id"], data_file("pos_sales_valid.csv"))
        assert r.status_code == 202, r.text
        wait_for_run(client, admin_headers, r.json()["run_id"])
        run_ids.append(r.json()["run_id"])

    r = client.get(f"/api/ingestion/runs?source_id={new_source['id']}", headers=admin_headers)
    assert r.status_code == 200, r.text
    body = r.json()
    items = body["items"] if isinstance(body, dict) else body  # TODO(pending Aline): page shape
    listed = [run["id"] for run in items]
    assert listed[:2] == run_ids[::-1], f"expected newest first, got {listed}"
