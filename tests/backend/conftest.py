"""Fixtures for the backend QA tests (tests/backend: api + ingestion).

The tests talk to the running InsightFlow API over HTTP, the same way the
dashboard does. Start the app first (docker compose up --build), then run:

    pytest tests/backend            # all backend QA tests (API + ingestion)
    pytest tests/backend/ingestion  # only card #40

Settings (environment variables):
    INSIGHTFLOW_BASE_URL   default http://localhost:8000
    REQUIRE_API            set to 1 in CI: fail (not skip) if the API is down
    ADMIN_EMAIL / ADMIN_PASSWORD, USER_EMAIL / USER_PASSWORD
                           default: the dev accounts from Aline's doc

Endpoints and status codes follow Aline's doc
"InsightFlow backend: auth and ingestion details for QA" (15 Dec 2026).
"""
import os
import time
from pathlib import Path

import httpx
import pytest

DATA_DIR = Path(__file__).parent / "data"
BASE_URL = os.getenv("INSIGHTFLOW_BASE_URL", "http://localhost:8000")
ADMIN_EMAIL = os.getenv("ADMIN_EMAIL", "admin@amalitech.com")
ADMIN_PASSWORD = os.getenv("ADMIN_PASSWORD", "password123")
USER_EMAIL = os.getenv("USER_EMAIL", "user@amalitech.com")
USER_PASSWORD = os.getenv("USER_PASSWORD", "password123")
# In CI set REQUIRE_API=1 so a missing API fails the run instead of skipping everything.
REQUIRE_API = os.getenv("REQUIRE_API") == "1"

FINISHED = {"success", "failed"}


# ---------- connection ----------

@pytest.fixture(scope="session")
def client():
    """HTTP client for the API. Skips every test if the API is not running."""
    with httpx.Client(base_url=BASE_URL, timeout=30) as c:
        try:
            c.get("/api/health")
        except httpx.ConnectError:
            msg = f"InsightFlow API is not running at {BASE_URL}"
            if REQUIRE_API:
                pytest.fail(msg + " (REQUIRE_API=1, so this is a failure, not a skip)")
            pytest.skip(msg)
        yield c


# ---------- logins ----------
# Login is rate-limited to 5 attempts per minute per IP, so we log in once
# per session and reuse the token everywhere.

def login(client, email, password, retry_on_429=True):
    """POST /api/auth/login. If the rate limit (5/min per IP) is hit, wait once and retry."""
    r = client.post("/api/auth/login", data={"username": email, "password": password})
    if r.status_code == 429 and retry_on_429:
        time.sleep(int(r.headers.get("Retry-After", 60)) + 1)
        r = client.post("/api/auth/login", data={"username": email, "password": password})
    return r


@pytest.fixture(scope="session")
def admin_headers(client):
    r = login(client, ADMIN_EMAIL, ADMIN_PASSWORD)
    assert r.status_code == 200, f"Admin login failed: {r.status_code} {r.text}"
    return {"Authorization": f"Bearer {r.json()['access_token']}"}


@pytest.fixture(scope="session")
def user_headers(client):
    r = login(client, USER_EMAIL, USER_PASSWORD)
    assert r.status_code == 200, f"User login failed: {r.status_code} {r.text}"
    return {"Authorization": f"Bearer {r.json()['access_token']}"}


# ---------- test data ----------

@pytest.fixture
def data_file():
    """Return the path of a file in tests/data/, e.g. data_file("pos_sales_valid.csv")."""
    def _get(name: str) -> Path:
        path = DATA_DIR / name
        assert path.exists(), f"Test data file not found: {path}"
        return path
    return _get


# ---------- ingestion helpers ----------

@pytest.fixture(scope="session")
def ingestion_api(client, admin_headers):
    """Skip ingestion tests until Aline's ingestion endpoints exist."""
    r = client.get("/api/ingestion/sources", headers=admin_headers)
    if r.status_code in (404, 405):
        pytest.skip("Ingestion API not built yet (GET /api/ingestion/sources returns 404)")


@pytest.fixture
def csv_source(client, admin_headers, ingestion_api):
    """Register a fresh CSV source for one test and return its id.

    A fresh source per test avoids 409 (a run already pending for this source).
    """
    name = f"qa-csv-{time.time_ns()}"
    # TODO(pending Aline): exact config fields for a csv source
    r = client.post("/api/ingestion/sources", headers=admin_headers,
                    json={"name": name, "type": "csv", "config": {}})
    assert r.status_code == 201, f"Could not register CSV source: {r.status_code} {r.text}"
    return r.json()["id"]


def upload_csv(client, headers, source_id, path, filename=None):
    """Trigger a CSV run by uploading a file. Returns the raw response."""
    with open(path, "rb") as f:
        return client.post(f"/api/ingestion/sources/{source_id}/runs", headers=headers,
                           files={"file": (filename or Path(path).name, f, "text/csv")})


def wait_for_run(client, headers, run_id, timeout=60):
    """Poll a run until it is success or failed. Returns the final run JSON."""
    deadline = time.time() + timeout
    while time.time() < deadline:
        r = client.get(f"/api/ingestion/runs/{run_id}", headers=headers)
        assert r.status_code == 200, f"Run status failed: {r.status_code} {r.text}"
        run = r.json()
        assert run["status"] in {"pending", "running", "success", "failed"}, run
        if run["status"] in FINISHED:
            return run
        time.sleep(0.5)
    pytest.fail(f"Run {run_id} did not finish within {timeout}s")


@pytest.fixture
def ingest_csv(client, admin_headers, csv_source):
    """Upload a CSV to a fresh source and wait for the run to finish.

    Returns (trigger_response, final_run_or_None).
    """
    def _ingest(path, filename=None):
        r = upload_csv(client, admin_headers, csv_source, path, filename)
        if r.status_code != 202:
            return r, None
        body = r.json()
        assert body["status"] == "pending" and "run_id" in body, body
        return r, wait_for_run(client, admin_headers, body["run_id"])
    return _ingest

