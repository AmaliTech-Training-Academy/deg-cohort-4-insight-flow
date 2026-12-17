"""Card #42 - API tests: ingestion endpoints (US-04, US-07, US-13).

Source: Aline's code on develop (backend/app/api/routes/ingestion.py) and her QA doc.
Every ingestion endpoint is ADMIN only: no token -> 401, USER -> 403.
"""
import pytest

from tests.backend.conftest import upload

pytestmark = [pytest.mark.api, pytest.mark.usefixtures("ingestion_api")]

UNKNOWN_RUN = "00000000-0000-4000-8000-000000000000"

ENDPOINTS = [
    ("POST", "/api/ingestion/uploads/pos_sales"),
    ("POST", "/api/ingestion/runs"),
    ("GET", "/api/ingestion/runs"),
    ("GET", f"/api/ingestion/runs/{UNKNOWN_RUN}"),
    ("POST", f"/api/ingestion/runs/{UNKNOWN_RUN}/fail"),
]


# ---------- 401 / 403 ----------

@pytest.mark.parametrize("method,path", ENDPOINTS)
def test_api20_every_ingestion_endpoint_needs_a_token(client, method, path):
    assert client.request(method, path).status_code == 401, f"{method} {path}"


@pytest.mark.parametrize("method,path", ENDPOINTS)
def test_api21_user_gets_403_on_every_ingestion_endpoint(client, user_headers, method, path):
    # US-13: USER views reports only; uploads, runs and run status are ADMIN only
    r = client.request(method, path, headers=user_headers)
    assert r.status_code == 403, f"{method} {path} gave {r.status_code}"


# ---------- run status ----------

def test_api27_run_status_has_all_documented_fields(client, admin_headers, clean_slate, run_once):
    run = run_once()
    r = client.get(f"/api/ingestion/runs/{run['run_id']}", headers=admin_headers)
    assert r.status_code == 200
    expected = {"run_id", "status", "triggered_by", "started_at", "finished_at", "pos_sales_rows",
                "online_orders_rows", "feedback_rows", "inventory_rows", "error_message"}
    assert expected <= r.json().keys(), f"missing: {expected - r.json().keys()}"
    me = client.get("/api/auth/me", headers=admin_headers).json()
    assert r.json()["triggered_by"] == me["id"]


def test_api28_unknown_run_returns_404(client, admin_headers):
    assert client.get(f"/api/ingestion/runs/{UNKNOWN_RUN}", headers=admin_headers).status_code == 404


def test_api29_badly_formed_run_id_returns_422(client, admin_headers):
    assert client.get("/api/ingestion/runs/not-a-uuid", headers=admin_headers).status_code == 422


# ---------- run history ----------

def test_api30_run_history_is_newest_first(client, admin_headers, clean_slate, run_once):
    ids = []
    for _ in range(2):
        run = run_once()
        ids.append(run["run_id"])
        client.post(f"/api/ingestion/runs/{run['run_id']}/fail", headers=admin_headers)
    history = client.get("/api/ingestion/runs", headers=admin_headers)
    assert history.status_code == 200
    assert [r["run_id"] for r in history.json()][:2] == ids[::-1]


def test_api31_run_history_paginates(client, admin_headers, clean_slate):
    everything = client.get("/api/ingestion/runs?limit=100", headers=admin_headers).json()
    assert len(everything) >= 2, "clean_slate leaves at least one finished run"
    page = client.get("/api/ingestion/runs?limit=1&offset=1", headers=admin_headers).json()
    assert [r["run_id"] for r in page] == [everything[1]["run_id"]]


@pytest.mark.parametrize("query", ["limit=0", "limit=101", "offset=-1"])
def test_api31b_out_of_range_paging_returns_422(client, admin_headers, query):
    assert client.get(f"/api/ingestion/runs?{query}", headers=admin_headers).status_code == 422


# ---------- closing a run ----------

def test_api32b_closing_unknown_run_returns_404(client, admin_headers):
    r = client.post(f"/api/ingestion/runs/{UNKNOWN_RUN}/fail", headers=admin_headers)
    assert r.status_code == 404


def test_api33_closing_a_finished_run_returns_409(client, admin_headers, clean_slate, run_once):
    run = run_once()
    # Close it once if it is still active; either way it is finished afterwards.
    client.post(f"/api/ingestion/runs/{run['run_id']}/fail", headers=admin_headers)
    again = client.post(f"/api/ingestion/runs/{run['run_id']}/fail", headers=admin_headers)
    assert again.status_code == 409


# ---------- errors never leak details ----------

def test_api34_upload_error_never_echoes_file_content(client, admin_headers):
    secret = b"TOP-SECRET-VALUE"
    r = upload(client, admin_headers, "pos_sales", content=b"only_one_column\n" + secret + b"\n",
               filename="x.csv")
    assert r.status_code == 422
    assert "TOP-SECRET-VALUE" not in r.text
