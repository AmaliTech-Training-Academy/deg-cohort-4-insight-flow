# InsightFlow

A retail business intelligence pipeline built by **Team 2** (AmaliTech DEG Cohort 4) in the
sprint of 14–18 December 2026.

Retail managers in Ghana and Rwanda had their numbers in four places: store tills (POS CSV
files), the online orders feed, customer surveys and the inventory database. InsightFlow
brings them together: it ingests every source, validates every row, loads a star schema
warehouse, checks that the totals add up, and shows the key metrics on a dashboard with
admin and user roles.

![Deployment plan](deployment-flow.png)

## What it does

| Step | Who does it | Where |
|---|---|---|
| Upload POS sales and survey CSVs; read the orders feed and the inventory database | Backend | `backend/app/services/ingestion.py` |
| Validate and clean every row; reject bad rows with a rule and a reason | Backend (data quality rules) | `backend/app/services/validation.py` |
| Hand the run to the ETL worker through a Redis queue | Backend | `backend/app/services/etl_queue.py` |
| Load the star schema warehouse (idempotent upserts) | ETL worker | `data-engineering/etl/` |
| Reconcile: raw = clean + rejected = loaded, totals match | ETL worker | `data-engineering/quality/reconcile.py` |
| Compute the five business metrics | Metrics API | `data-engineering/business_metrics.py` |
| Show the report, the sales trace and the data imports | Dashboard | `frontend/` |

A run moves through `running → ingested → validated → loaded → reconciled` (or `failed`).
The backend owns the first three steps, the ETL worker the last two.

## Architecture

```
4 sources ─► Backend (FastAPI) ─► Staging (PostgreSQL) ─► Redis queue
                                                              │
Dashboard (React) ◄─ Metrics API ◄─ Warehouse (star schema) ◄─ ETL worker (pandas)
```

| Service (Docker Compose) | Role | Host port |
|---|---|---|
| `frontend` | React dashboard (nginx) | 3000 |
| `backend` | FastAPI: auth, ingestion, validation, metrics API | 8000 |
| `postgres` | app database and the `staging` schema (raw, clean, rejected rows) | 5433 |
| `data-postgres` | inventory source database (seeded from `data-generator/source_db`) | 5434 |
| `redis` | queue from the backend to the ETL worker | 6379 |
| `backend-migrate` | one-off job: backend migrations | — |
| `postgres-warehouse` | the star schema warehouse | 5435 |
| `warehouse-migrate` | one-off job: warehouse migrations (`alembic upgrade head`) | — |
| `etl-worker` | loads and reconciles each validated run | — |

## Quick start

Requirements: Docker Desktop (with Docker Compose v2) and Git.

```powershell
git clone https://github.com/AmaliTech-Training-Academy/deg-cohort-4-insight-flow.git
cd deg-cohort-4-insight-flow
Copy-Item .env.example .env          # macOS / Linux: cp .env.example .env
docker compose up -d --build
docker compose ps -a                  # the two *-migrate jobs should show Exited (0)
docker compose exec backend python -m scripts.seed_dev_users
```

Open http://localhost:3000 and log in:

| Account | Email | Password | Can |
|---|---|---|---|
| Admin | `admin@amalitech.com` | `password123` | import data, run the pipeline, manage sources and users, view reports |
| User | `user@amalitech.com` | `password123` | view reports |

These are development accounts only: the seed script refuses to run unless `ENVIRONMENT=dev`.

**Try it:** as admin, open *Data imports*, upload `data-generator/files/pos_sales.csv` and
`data-generator/files/feedback.csv`, then start a run. It should end **reconciled** in a few
seconds, and the *Overview* report then shows the sample data.

Stop with `docker compose down` (add `-v` only to delete all data).

## Sample data and expected results

`data-generator/` produces the sample data with a fixed seed (42) and an answer key,
`data-generator/expected/manifest.json`. A full run on the sample data gives:

| Source | Received | Rejected | Loaded |
|---|---|---|---|
| POS sales (`pos_csv`) | 343 | 12 | 331 |
| Online orders (`orders_api`) | 192 | 9 | 183 |
| Inventory (`inventory_db`) | 211 | 5 | 206 |
| Customer feedback (`feedback_csv`) | 223 | 9 | 214 |

Totals: **514 sales, 61,250.50 USD revenue, 1,286 units, average rating 3.88.**

## Tests

```powershell
pip install -r requirements-test.txt
pytest tests/backend          # API tests (the Compose stack must be running)
pytest tests/etl tests/quality  # ETL, worker and reconciliation (local test databases)
cd backend; pytest            # backend unit tests
```

Details: [tests/README.md](tests/README.md) and
[data-engineering/WAREHOUSE.md](data-engineering/WAREHOUSE.md) (section 4.3).
GitHub Actions runs the backend and data engineering tests on every pull request into `develop`.

## Documentation

| Topic | Document |
|---|---|
| Warehouse, ETL pipeline, load strategy, lineage, acceptance run | [data-engineering/WAREHOUSE.md](data-engineering/WAREHOUSE.md) |
| Validation rules and data quality | [data-engineering/quality/validation.md](data-engineering/quality/validation.md) |
| Business metric definitions | [data-engineering/METRICS.md](data-engineering/METRICS.md) |
| Metrics API contract | [data-engineering/API_CONTRACT.md](data-engineering/API_CONTRACT.md) |
| Sample data generator | [data-generator/README.md](data-generator/README.md) |
| Dashboard | [frontend/README.md](frontend/README.md) |
| QA test plan and bug report | [docs/qa/](docs/qa/) |
| Deployment plan (AWS) | [deployment-flow.png](deployment-flow.png) ([draw.io source](deployment-flow.drawio)) |

## Repository layout

```
backend/             FastAPI app, migrations, unit tests
data-engineering/    warehouse migrations, ETL worker, reconciliation, metrics, reports
data-generator/      sample data, answer key, inventory seed
frontend/            React dashboard
tests/               QA test suites (backend, data engineering, end to end)
docs/qa/             test plan and bug report
docker-compose.yml   the whole stack
```

## Tech stack

Python 3.14 · FastAPI · SQLAlchemy · PostgreSQL 16 · Redis 7 · pandas · Alembic · React ·
Chart.js · Docker Compose · GitHub Actions · pytest.

## Team

| Name | Role |
|---|---|
| Japhet Rwamugema | Product Owner |
| David Bonfils Kamanda | Data Engineer A (pipeline and warehouse), Scrum Master |
| Olivier Kwizera | Data Engineer B (business metrics and reports) |
| Prince Dushimimana | Data quality and sample data |
| Aline Niyonizera | Backend |
| Taylor Bingi | Frontend |
| Annick Ujeneza | QA |
| Clement Nsengiyumva | DevOps |

## How we worked

Feature branches → pull request → review → `develop`; nobody pushes to `main`. Work is
tracked on the team's GitHub Projects board.
