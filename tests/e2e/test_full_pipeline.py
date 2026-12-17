"""End-to-end tests (US-01 to US-13): Prince's full sample data through the whole system.

    upload pos_sales.csv + feedback.csv -> run -> ingested -> validated -> loaded -> reconciled
    -> warehouse totals match Prince's manifest -> metrics API answers from the warehouse

Needs the full stack running (backend, ETL worker, Redis, warehouse) with the orders file
(ORDERS_JSON_PATH) and the inventory database (INVENTORY_DATABASE_URL) switched on.
Running it again is safe: the load is idempotent, the totals stay the same.
"""
import json
import time
from pathlib import Path

import pytest
from sqlalchemy import text

from tests.backend.conftest import close_active_runs

pytestmark = [pytest.mark.e2e, pytest.mark.usefixtures("ingestion_api")]

GENERATOR = Path(__file__).parents[2] / "data-generator"
MANIFEST = json.loads((GENERATOR / "expected" / "manifest.json").read_text())
ORDER = ["running", "ingested", "validated", "loaded", "reconciled"]
QA_ROWS = "source_record_id NOT LIKE 'QA-%'"          # leave out rows from other QA tests


@pytest.fixture(scope="module")
def full_run(client, admin_headers):
    """Upload Prince's files, trigger one run, record every status until it finishes."""
    close_active_runs(client, admin_headers)
    for kind in ("pos_sales", "feedback"):
        path = GENERATOR / "files" / f"{kind}.csv"
        r = client.post(f"/api/ingestion/uploads/{kind}", headers=admin_headers,
                        files={"file": (path.name, path.read_bytes(), "text/csv")})
        assert r.status_code == 201, r.text
    r = client.post("/api/ingestion/runs", headers=admin_headers)
    assert r.status_code == 202, r.text
    run_id, seen = r.json()["run_id"], []
    deadline = time.time() + 180
    while time.time() < deadline:
        run = client.get(f"/api/ingestion/runs/{run_id}", headers=admin_headers).json()
        if not seen or seen[-1] != run["status"]:
            seen.append(run["status"])
        if run["status"] in ("reconciled", "failed"):
            break
        time.sleep(0.2)
    return {"run": run, "seen": seen}


# ---------- the run ----------

def test_e2e01_run_goes_all_the_way_to_reconciled(full_run):
    run, seen = full_run["run"], full_run["seen"]
    assert run["status"] == "reconciled", f"ended {run['status']}: {run['error_message']} (seen {seen})"
    assert run["error_message"] is None
    assert run["finished_at"] is not None
    positions = [ORDER.index(s) for s in seen]
    assert positions == sorted(positions), f"statuses went backwards: {seen}"


@pytest.mark.parametrize("source,field", [
    ("pos_csv", "pos_sales_rows"), ("feedback_csv", "feedback_rows"),
    ("orders_api", "online_orders_rows"), ("inventory_db", "inventory_rows"),
])
def test_e2e02_every_source_stored_all_its_raw_rows(full_run, source, field):
    value = full_run["run"][field]
    if value is None:
        pytest.skip(f"{source} is not switched on for this server")
    assert value == MANIFEST["sources"][source]["raw_rows"]


# ---------- the warehouse (ETL-06) ----------

def scalar(engine, sql):
    with engine.connect() as conn:
        return conn.execute(text(sql)).scalar_one()


@pytest.mark.parametrize("source", ["pos_csv", "orders_api"])
def test_e2e03_sales_in_the_warehouse_match_the_manifest(full_run, warehouse, source):
    expected = MANIFEST["sources"][source]
    where = f"source_name = '{source}' AND {QA_ROWS}"
    assert scalar(warehouse, f"SELECT COUNT(*) FROM fact_sales WHERE {where}") == expected["expected_loaded"]
    assert float(scalar(warehouse, f"SELECT SUM(total_amount) FROM fact_sales WHERE {where}")) \
        == pytest.approx(expected["expected_revenue"], abs=0.005)
    assert scalar(warehouse, f"SELECT SUM(quantity) FROM fact_sales WHERE {where}") == expected["expected_units"]


def test_e2e04_feedback_and_inventory_in_the_warehouse_match_the_manifest(full_run, warehouse):
    t = MANIFEST["totals"]
    assert scalar(warehouse, f"SELECT COUNT(*) FROM fact_feedback WHERE {QA_ROWS}") == t["expected_loaded_feedback"]
    assert scalar(warehouse, f"SELECT COUNT(*) FROM fact_inventory WHERE {QA_ROWS} "
                             f"AND source_record_id NOT LIKE '2027-%'") == t["expected_loaded_inventory"]
    avg = scalar(warehouse, f"SELECT ROUND(AVG(rating), 2) FROM fact_feedback WHERE {QA_ROWS}")
    assert float(avg) == MANIFEST["sources"]["feedback_csv"]["expected_avg_rating"]


def test_e2e05_etl_run_log_says_success_for_every_table(full_run, warehouse):
    run_id = full_run["run"]["run_id"]
    with warehouse.connect() as conn:
        rows = dict(conn.execute(text("SELECT target_table, status FROM etl_run_log "
                                      "WHERE run_id = :r"), {"r": run_id}).all())
    assert rows == {t: "success" for t in ("dim_customer", "fact_sales", "fact_feedback", "fact_inventory")}


# ---------- the metrics API (MET-03, MET-10) ----------

METRICS = ["daily-revenue", "top-products", "satisfaction", "inventory-turnover", "regional-comparison"]
START, END = MANIFEST["date_range"]


@pytest.mark.parametrize("metric", METRICS)
def test_e2e06_user_can_read_every_metric_but_not_without_a_token(full_run, client, user_headers, metric):
    # US-13: USER views reports
    assert client.get(f"/api/metrics/{metric}", headers=user_headers).status_code == 200
    assert client.get(f"/api/metrics/{metric}").status_code == 401


def test_e2e07_daily_revenue_from_the_api_equals_the_warehouse(full_run, client, user_headers, warehouse):
    r = client.get(f"/api/metrics/daily-revenue?start_date={START}&end_date={END}", headers=user_headers)
    assert r.status_code == 200, r.text
    body = r.json()
    total = scalar(warehouse, f"""SELECT SUM(f.total_amount) FROM fact_sales f
                                  JOIN dim_date d ON f.date_key = d.date_key
                                  WHERE d.full_date BETWEEN '{START}' AND '{END}'""")
    assert body["summary"]["days"] == 90
    assert body["summary"]["total_revenue"] == pytest.approx(float(total), abs=0.01)


def test_e2e08_regional_comparison_covers_ghana_and_rwanda(full_run, client, user_headers):
    # US-11
    r = client.get(f"/api/metrics/regional-comparison?start_date={START}&end_date={END}", headers=user_headers)
    assert r.status_code == 200, r.text
    regions = {row["region"] for row in r.json()["rows"]}
    assert regions == {"Ghana-Accra", "Ghana-Kumasi", "Rwanda-Kigali", "Rwanda-Huye"}
    assert round(sum(row["revenue_share_percent"] for row in r.json()["rows"]), 1) == 100.0


def test_e2e09_top_products_returns_five_ranked(full_run, client, user_headers):
    # US-09
    r = client.get(f"/api/metrics/top-products?start_date={START}&end_date={END}", headers=user_headers)
    assert r.status_code == 200, r.text
    rows = r.json()["rows"]
    assert len(rows) == 5 and [row["rank"] for row in rows] == [1, 2, 3, 4, 5]
    revenues = [row["revenue"] for row in rows]
    assert revenues == sorted(revenues, reverse=True)
