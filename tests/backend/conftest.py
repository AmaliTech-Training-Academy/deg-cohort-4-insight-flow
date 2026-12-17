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
import uuid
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


# ---------- ingestion helpers (Aline's flow: upload -> run -> status) ----------
# POST /api/ingestion/uploads/{pos_sales|feedback}  -> 201, file saved as pending
# POST /api/ingestion/runs                          -> 202, run "running" -> "ingested" (or "failed")
# GET  /api/ingestion/runs/{run_id}                 -> status and raw row counts per source
# POST /api/ingestion/runs/{run_id}/fail            -> admin closes an active run
# Full chain on develop (17 Dec): running -> ingested -> validated -> loaded -> reconciled.
# A run stays ACTIVE until it is reconciled, failed or closed, and only one run can be
# active, so the tests close every run they start.

ACTIVE = {"running", "ingested", "validated", "loaded"}
# The backend validates straight after ingesting (Aline, 17 Dec), so a finished run is at
# least "validated". With the ETL worker running it carries on to "loaded" and "reconciled";
# without it (e.g. the CI backend job) it stays "validated".
VALIDATED_OR_LATER = {"validated", "loaded", "reconciled"}


@pytest.fixture(scope="session")
def ingestion_api(client, admin_headers):
    """Skip ingestion tests until Aline's ingestion endpoints exist."""
    r = client.get("/api/ingestion/runs", headers=admin_headers)
    if r.status_code in (404, 405):
        pytest.skip("Ingestion API not built yet (GET /api/ingestion/runs returns 404)")


def make_unique(content: bytes) -> bytes:
    """Same CSV data, but bytes no earlier upload had.

    The backend refuses a file whose exact bytes were already uploaded (409), so a test
    that reuses a data file adds an extra column, qa_upload, with a new value. Extra
    columns are ignored (ING-21), so rows, row counts and errors stay the same. Empty
    and non-text files are returned unchanged.
    """
    try:
        text = content.decode("utf-8")
    except UnicodeDecodeError:
        return content
    if not text.strip():
        return content
    tag = uuid.uuid4().hex[:12]
    nl = "\r\n" if "\r\n" in text else "\n"
    lines = text.split(nl)
    lines = [line if not line else line + (",qa_upload" if i == 0 else f",{tag}")
             for i, line in enumerate(lines)]
    return nl.join(lines).encode("utf-8")


def upload(client, headers, kind, path=None, content=None, filename=None, unique=True):
    """Upload a CSV file (from tests/backend/data or raw bytes). Returns the raw response.

    A .csv file read from `path` is made unique first (see make_unique), so tests do not
    trip the duplicate-file rule. Pass unique=False, or raw `content`, to send exact bytes.
    """
    if path is not None:
        content, filename = Path(path).read_bytes(), filename or Path(path).name
        if unique and Path(path).suffix == ".csv":
            content = make_unique(content)
    return client.post(f"/api/ingestion/uploads/{kind}", headers=headers,
                       files={"file": (filename, content, "text/csv")})


def trigger_run(client, headers):
    return client.post("/api/ingestion/runs", headers=headers)


def wait_for_run(client, headers, run_id, timeout=60):
    """Poll a run until it is past ingestion (neither "running" nor "ingested"). Returns the run JSON."""
    deadline = time.time() + timeout
    while time.time() < deadline:
        r = client.get(f"/api/ingestion/runs/{run_id}", headers=headers)
        assert r.status_code == 200, f"Run status failed: {r.status_code} {r.text}"
        run = r.json()
        if run["status"] not in ("running", "ingested"):
            return run
        time.sleep(0.5)
    pytest.fail(f"Run {run_id} was still {run['status']} after {timeout}s")


def close_active_runs(client, headers):
    """Close every active run, so a new one can start."""
    for run in client.get("/api/ingestion/runs?limit=100", headers=headers).json():
        if run["status"] in ACTIVE:
            if run["status"] == "running":
                wait_for_run(client, headers, run["run_id"])
            client.post(f"/api/ingestion/runs/{run['run_id']}/fail", headers=headers)


@pytest.fixture
def clean_slate(client, admin_headers, ingestion_api):
    """No active run and no pending uploads before the test; no active run after it.

    Pending uploads from earlier tests are used up by one throwaway run, so a test's
    run counts only its own files.
    """
    close_active_runs(client, admin_headers)
    r = trigger_run(client, admin_headers)
    assert r.status_code == 202, r.text
    wait_for_run(client, admin_headers, r.json()["run_id"])
    close_active_runs(client, admin_headers)
    yield
    close_active_runs(client, admin_headers)


@pytest.fixture
def run_once(client, admin_headers):
    """Trigger one run, wait until it is past ingestion, return it."""
    def _run():
        r = trigger_run(client, admin_headers)
        assert r.status_code == 202, r.text
        assert r.json()["status"] == "running", r.json()
        return wait_for_run(client, admin_headers, r.json()["run_id"])
    return _run
