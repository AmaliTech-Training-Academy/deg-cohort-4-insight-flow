# InsightFlow QA tests

Owner: Annick Ujeneza (QA). Python 3.14, pytest. Run every command from the repo root.

```
tests/
├── conftest.py              shared settings (an empty test folder is not a failure)
├── backend/                 the API, tested over HTTP while the app is running
│   ├── conftest.py          API client, logins, upload helpers
│   ├── data/                small CSV files used by the ingestion tests
│   ├── api/                 card #42: auth, users, ingestion endpoints
│   └── ingestion/           card #40: CSV upload and pipeline trigger
├── data_engineering/        the warehouse and the metrics
    ├── conftest.py          warehouse connection (WAREHOUSE_DATABASE_URL)
    ├── validation/          card #41: validation and cleansing (US-05)
    ├── etl/                 card #41: star schema and ETL (US-06, US-07)
    └── metrics/             card #41: business metrics (US-08 to US-11)
└── e2e/                     whole system: Prince's full data -> reconciled -> warehouse -> metrics API
```

## Setup (once)

```
pip install -r requirements-test.txt
```

## Commands

| What | Command |
|---|---|
| Everything | `pytest` |
| Backend (API + ingestion) | `pytest tests/backend` |
| Data engineering (validation + ETL + metrics) | `pytest tests/data_engineering` |
| End-to-end (full stack running) | `pytest tests/e2e` |

## Settings (environment variables)

| Variable | Used by | Default |
|---|---|---|
| `INSIGHTFLOW_BASE_URL` | backend | `http://localhost:8000` |
| `REQUIRE_API=1` | backend, in CI | not set: tests skip if the API is down; set: they fail |
| `WAREHOUSE_DATABASE_URL` | data engineering | not set: warehouse tests skip (same variable as David's Alembic setup) |
| `STAGING_DATABASE_URL` | data engineering (pipeline tests) | not set: pipeline tests skip; must be a local database whose name contains `staging` |
| `RUN_RATE_LIMIT_TEST=1` | backend | not set: the rate-limit test (API-17) is skipped |

Run `tests/e2e` before `tests/data_engineering` on a fresh warehouse: it loads Prince's full
sample data, which ETL-06 and MET-03b check. QA rows (ids starting with `QA-`) are ignored there.

The backend run takes about 4 minutes: login is limited to 5 attempts a minute, and the tests wait when they hit it.
