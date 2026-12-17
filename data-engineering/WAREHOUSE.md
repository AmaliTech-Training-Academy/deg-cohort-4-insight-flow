# InsightFlow — Data Warehouse & ETL Pipeline

Owner: David Bonfils Kamanda (Data Engineer A — Pipeline & Warehouse)

The warehouse is a PostgreSQL star schema (`insightflow_warehouse`, compose service
`postgres-warehouse`). It is filled by the ETL worker from the backend's
`staging.clean_*` tables and read by the metrics (`business_metrics.py`, see
[METRICS.md](METRICS.md) and [API_CONTRACT.md](API_CONTRACT.md)).

| Folder | What is in it |
|---|---|
| `warehouse/` | Alembic migrations `001`–`004`: the schema and its fixed seed data |
| `etl/` | The pipeline (`extract`, `transform`, `load`, `pipeline`) and the Redis `worker` |
| `../tests/etl/` | Pipeline and worker tests (`etl01`–`etl11`) |

## 1. Star schema

Three fact tables, five dimensions. Every fact joins to its dimensions by
surrogate integer keys; the codes from staging (`P001`, `GH-ACC`, ...) live only
in the dimensions.

```mermaid
erDiagram
    dim_date     ||--o{ fact_sales     : date_key
    dim_product  ||--o{ fact_sales     : product_key
    dim_region   ||--o{ fact_sales     : region_key
    dim_customer ||--o{ fact_sales     : customer_key
    dim_channel  ||--o{ fact_sales     : channel_key
    dim_date     ||--o{ fact_feedback  : date_key
    dim_product  ||--o{ fact_feedback  : product_key
    dim_customer ||--o{ fact_feedback  : customer_key
    dim_channel  ||--o{ fact_feedback  : channel_key
    dim_date     ||--o{ fact_inventory : date_key
    dim_product  ||--o{ fact_inventory : product_key
    dim_region   ||--o{ fact_inventory : region_key

    fact_sales {
        bigint sales_key PK
        int date_key FK
        int product_key FK
        int region_key FK
        int customer_key FK
        int channel_key FK
        int quantity
        numeric unit_price
        numeric total_amount
    }
    fact_feedback {
        bigint feedback_key PK
        int date_key FK
        int product_key FK
        int customer_key FK
        int channel_key FK
        smallint rating
        text comment
    }
    fact_inventory {
        bigint inventory_key PK
        int date_key FK
        int product_key FK
        int region_key FK
        int stock_on_hand
        numeric unit_cost
        numeric stock_value
    }
```

Every fact row also carries **lineage** columns: `source_name`, `source_record_id`,
`run_id` (the pipeline run that last loaded it) and `loaded_at`.

### Fact tables

| Table | Grain (one row = ...) | Natural key (UNIQUE, used by the upsert) | Measures | Rules (CHECK) |
|---|---|---|---|---|
| `fact_sales` | one sale line: one POS sale or one online order, one product | `(source_name, source_record_id)` | `quantity`, `unit_price` NUMERIC(10,2), `total_amount` NUMERIC(12,2) | `quantity > 0`, `unit_price >= 0`, `total_amount = quantity * unit_price` |
| `fact_feedback` | one feedback entry | `(source_name, source_record_id)` | `rating` 1–5, `comment` (may be NULL) | `rating BETWEEN 1 AND 5` |
| `fact_inventory` | one product in one region on one snapshot date (periodic snapshot) | `(date_key, product_key, region_key)` | `stock_on_hand`, `unit_cost` NUMERIC(10,2), `stock_value` NUMERIC(12,2) | `stock_on_hand >= 0`, `unit_cost >= 0` |

Notes:
- `fact_sales` holds both channels: POS (`pos_csv`, channel `in_store`) and online
  orders (`orders_api`, channel `online`).
- `fact_feedback` has no region: the feedback source does not record one.
- Money is `NUMERIC`, never float, and is computed in Python as `Decimal`.
- Indexes on the foreign keys the metrics filter by: `fact_sales(date_key)`,
  `(product_key)`, `(region_key)`, `fact_feedback(product_key)`,
  `fact_inventory(product_key)`. PostgreSQL does not index foreign keys by itself.

### Dimension tables

| Table | Key | Business key (UNIQUE) | Rows | Filled by |
|---|---|---|---|---|
| `dim_date` | `date_key` = the date as `YYYYMMDD` (e.g. `20261102`) | `full_date` | 1,095 (2025-01-01 to 2027-12-31) | migration `004` |
| `dim_product` | `product_key` (identity) | `product_code` | 5: P001–P005 | migration `004` |
| `dim_region` | `region_key` (identity) | `region_code` | 4: GH-ACC, GH-KUM, RW-KGL, RW-HUY | migration `004` |
| `dim_channel` | `channel_key` (identity) | `channel_code` | 2: `in_store`, `online` | migration `004` |
| `dim_customer` | `customer_key` (identity) | `customer_id` (1000–9999) | grows with the data | the ETL |

- `dim_date` columns: `day`, `month`, `month_name`, `quarter`, `year`,
  `day_of_week` (1 = Monday ... 7 = Sunday), `day_name`, `is_weekend`.
- `dim_product.is_stocked`: P005 *Service Pro* is a service, so it is `false` and
  the ETL refuses inventory rows for it.
- `dim_customer.first_seen_date`: the earliest date the customer appeared in any
  source; a later run only moves it earlier, never later.
- The products, regions and channels are the staging contract's reference values.

### etl_run_log

One row per pipeline run **per warehouse table**: primary key `(run_id, target_table)`.

| Column | Meaning |
|---|---|
| `status` | `running` → `success` or `failed` |
| `rows_read`, `rows_inserted`, `rows_updated` | counts for that table (`inserted + updated <= read`) |
| `started_at`, `finished_at`, `error_message` | timing, and the error if it failed |

`rows_read` larger than `inserted + updated` means rows that were already in the
warehouse unchanged (a re-run).

## 2. Pipeline

### 2.1 Run flow

A run is one trigger of the pipeline. Its status lives in the backend's
`staging.pipeline_runs`, the single source of truth (the Redis queue only says
"there is work").

```mermaid
stateDiagram-v2
    [*] --> running: admin triggers a run
    running --> ingested: backend stores every source raw
    ingested --> validated: backend runs validate_run
    validated --> loaded: worker runs run_pipeline
    loaded --> reconciled: worker runs reconcile_run
    running --> failed
    ingested --> failed
    validated --> failed
    loaded --> failed
    reconciled --> [*]
    failed --> [*]
```

| Step | Status after it | Who | Code |
|---|---|---|---|
| Trigger a run | `running` | backend | `POST /api/ingestion/runs` |
| Store every source as text in `staging.raw_*` | `ingested` | backend | `ingestion.py` `_ingest_step` |
| Check every row: good rows to `staging.clean_*`, bad rows to `staging.rejected_records` | `validated` | backend (Prince's `validate_run`) | `validation.py` |
| Hand-off: `LPUSH` the run id onto the Redis list `insightflow:etl:runs` | `validated` | backend | `etl_queue.py` |
| Load the warehouse from `staging.clean_*` | `loaded` | ETL worker | `etl/pipeline.py` `run_pipeline` |
| Check that the totals add up | `reconciled` | ETL worker (Prince's `reconcile_run`) | `quality/reconcile.py` |

**Status ownership:** the backend moves a run up to `validated`; the worker moves it from
`validated` onwards. Only one run can be active (`running` to `loaded`) at a time.

### 2.2 The ETL worker (`etl/worker.py`)

A separate container (`etl-worker`), so the warehouse code keeps its own dependencies
(SQLAlchemy 2.0, psycopg2, pandas) apart from the backend's.

| Rule | Why |
|---|---|
| Waits on the queue with `BRPOP` (5 s timeout) | picks up a run as soon as it is validated, and notices a stop request within 5 s |
| Takes a run only if its status is `validated`; anything else is logged and skipped | it never loads data that has not been validated, and never touches a finished run |
| Every status update is conditional: `loaded` only from `validated`, `reconciled` only from `loaded` | a run an admin closes while a step is running keeps the admin's status and message |
| A failure sets `failed` only from `validated` or `loaded` | never replaces an admin's "Closed by an admin" |
| `error_message` (shown to admins) holds our own messages (`ValueError`, `NotImplementedError`, `ReconciliationError`); any other error is stored as *"Warehouse load failed; the worker log has the details"* | no SQL or host names reach the dashboard; the full error is in the worker log |
| Recovery sweep: at start-up and every 5 minutes it processes runs still `validated` | a run whose id was lost (e.g. the worker crashed after `BRPOP`) does not block new runs |
| `docker stop` (SIGTERM) finishes the current run, then exits | no half-finished run |

### 2.3 One run: `run_pipeline(run_id)`

| Order | What | Transaction |
|---|---|---|
| 1 | `check_warehouse()`: migrated to `004` and the fixed dimensions seeded? | fail fast, nothing written |
| 2 | `extract_run(run_id)`: this run's rows from the 4 `staging.clean_*` tables only | read only |
| 3 | `dim_customer`: new customers inserted, `first_seen_date` kept at the earliest | its own commit (the facts need the keys) |
| 4 | `fact_sales`, `fact_feedback`, `fact_inventory` | **one** transaction: all three or none |

Each table load is written to `etl_run_log` (`running`, then `success` or `failed`); a
fact is logged `success` only **after** the commit, so the log never claims rows that
were rolled back.

### 2.4 Modules

| File | Responsibility |
|---|---|
| `etl/config.py` | settings from the environment / root `.env`: database URLs, `REDIS_URL`, queue name, sources and their clean tables |
| `etl/db.py` | one engine per database; `check_warehouse()` |
| `etl/extract.py` | reads one run's `staging.clean_*` rows into DataFrames |
| `etl/transform.py` | codes to surrogate keys (unknown code: the run fails with the record ids), date keys, `total_amount` and `stock_value` as exact `Decimal`, no inventory for non-stocked products |
| `etl/load.py` | the upserts (section 3) |
| `etl/run_log.py` | `etl_run_log` rows, each in its own transaction |
| `etl/pipeline.py` | `run_pipeline`: the order above |
| `etl/worker.py` | the queue, the statuses, the sweep |
| `etl/logging_config.py` | console + `data-engineering/logs/etl.log` |
| `quality/reconcile.py` (Prince) | `reconcile_run` (2.5) |

### 2.5 Reconciliation (`reconcile_run`, Prince)

For each source of the run: raw rows = clean + rejected; clean rows = rows in the
warehouse (by `run_id` and `source_name`); and the totals match: revenue and units for
sales, stock value and units for inventory, the rating total for feedback. All four
`etl_run_log` tables must be `success`. Any difference raises `ReconciliationError`
listing every problem in plain words; the run ends `failed` with that message.

### 2.6 When something goes wrong

| Problem | Result |
|---|---|
| Ingestion or validation fails | backend: run `failed`, generic message, nothing queued |
| A clean row has a code the warehouse does not know | `ValueError` with the record ids; facts rolled back; run `failed` |
| A fact load fails (e.g. a CHECK) | all three facts rolled back; `etl_run_log` `failed`; run `failed` |
| Totals do not match | `ReconciliationError`; run `failed` with the list of differences |
| The warehouse or staging database is down | run `failed` with the generic message; details in the log |
| Redis is down | the worker retries every 5 s; validated runs are also found by the sweep |
| An admin closes the run mid-step | the admin's status is kept. Rows already committed stay in the warehouse (idempotent, re-stamped by the next run that delivers them) |
| The worker crashes mid-run | at restart, a run still `validated` is swept up; a run left `loaded` is closed by an admin (it can be loaded again safely) |

## 3. Load strategy: idempotent and re-runnable

Every load is an **upsert** on a natural key, so loading the same data again never
creates duplicates, and a run can be repeated safely after any failure.

| Table | Natural key (UNIQUE) | On conflict |
|---|---|---|
| `fact_sales` | `(source_name, source_record_id)` | update only if a value changed |
| `fact_feedback` | `(source_name, source_record_id)` | update only if a value changed |
| `fact_inventory` | `(date_key, product_key, region_key)` | update only if a value changed |
| `dim_customer` | `customer_id` | keep the **earliest** `first_seen_date` |

The fact upsert (`etl/load.py`):

```sql
INSERT INTO fact_sales (...) VALUES (...)
ON CONFLICT (source_name, source_record_id) DO UPDATE
SET <every other column> = EXCLUDED.<column>, loaded_at = now()
WHERE (<current values>) IS DISTINCT FROM (<new values>)
RETURNING (xmax = 0) AS inserted   -- true = inserted, false = updated, no row = unchanged
```

| Situation | Result |
|---|---|
| The same run is loaded again | 0 inserted, 0 updated: nothing changes |
| A later run delivers the same record unchanged except its run | the row is **re-stamped** with the new `run_id` (`run_id` counts as a change), so `WHERE run_id = :run` always shows what a run delivered; reconciliation relies on this |
| A later run delivers the record with a new value (e.g. a corrected price) | 1 updated |
| A load fails half-way | the three facts are one transaction: none of them is saved, so the run can simply be loaded again |

Other choices:
- Surrogate keys are looked up by business code (`P003` → `product_key`), never assumed,
  so a re-seeded dimension cannot point facts at the wrong row.
- The ETL never deletes facts: the warehouse keeps the history of every run.
- Money is `Decimal` end to end (read from staging with `coerce_float=False`).
- `NULL`-safe comparison: `IS DISTINCT FROM` treats two `NULL` comments as equal.

**Evidence (tests/etl/test_pipeline.py):**

| Test | Shows |
|---|---|
| `etl03` running the same run again changes nothing | idempotent: second load 0 inserted / 0 updated, same totals |
| `etl04` a run loads only its own rows | extract filters by `run_id` |
| `etl05` a failing fact rolls back every fact of the run | all-or-nothing facts, `etl_run_log` `failed` |

## 4. How to run it

### 4.1 With Docker Compose (the whole app)

```powershell
docker compose up -d --build
docker compose ps -a
```

| Service | Role | Port (host) |
|---|---|---|
| `postgres-warehouse` | the warehouse database | 5435 |
| `warehouse-migrate` | one-off job: `alembic upgrade head`, then exits | none |
| `etl-worker` | waits on Redis and loads runs | none |

`warehouse-migrate` should show **Exited (0)**: the migrations succeeded and
`etl-worker` was allowed to start. Settings come from the root `.env` (copy
`.env.example`): `WAREHOUSE_POSTGRES_USER`, `WAREHOUSE_POSTGRES_PASSWORD`,
`WAREHOUSE_POSTGRES_DB`, `WAREHOUSE_HOST_PORT`.

```powershell
docker compose logs -f etl-worker     # follow the worker
docker compose down                   # stop (add -v only to delete the data volumes)
```

Connect to the warehouse (e.g. DBeaver): `localhost:5435`, database
`insightflow_warehouse`, user `insightflow_wh`.

### 4.2 On a laptop, without Compose (development)

A local PostgreSQL on `localhost:5433` holding `insightflow_warehouse` (and
`insightflow_staging` for the tests), plus a local Redis on `6379`:

```powershell
docker run -d --name insightflow-wh-local -e POSTGRES_USER=insightflow_wh -e POSTGRES_PASSWORD=insightflow_wh_pass -e POSTGRES_DB=insightflow_warehouse -p 5433:5432 postgres:16-alpine
docker exec insightflow-wh-local createdb -U insightflow_wh insightflow_staging
docker run -d --name insightflow-redis-local -p 6379:6379 redis:7-alpine
```

From `data-engineering` with its virtual environment active
(`python -m venv venv`, `.\venv\Scripts\activate`, `pip install -r requirements.txt`):

```powershell
cd warehouse
alembic upgrade head          # create / update the schema (alembic current -> 004)
cd ..
python -m etl.pipeline <run_id>          # load one run by hand
$env:REDIS_URL="redis://localhost:6379/0"
python -m etl.worker                      # or run the worker (Ctrl+C to stop)
```

`alembic downgrade base` removes the warehouse tables (development only).
Compose and the laptop setup both use port 6379 and the laptop one 5433, so stop one
before starting the other (`docker compose down`).

### 4.3 Tests

```powershell
pytest tests/etl tests/quality
```

Expected: **31 passed** (18 ETL and worker tests, 13 reconciliation tests). They run
against the laptop databases above, reset the test data themselves, and refuse to run
against anything but `localhost` / `insightflow_staging`: if the databases are not
reachable they are **skipped**, not failed.

## 5. Acceptance run (evidence)

The whole chain in Docker Compose on the generator's sample data (seed 42), compared
with its answer key `data-generator/expected/manifest.json`.

Run `b064660d-481e-414e-9aef-6952b6839de7`, 17 Dec 2026: **reconciled** in about 1 second
(started 10:51:32.5 UTC, finished 10:51:33.6 UTC), no error message.

| Source | Raw | Rejected | Loaded | Totals in the warehouse | Manifest |
|---|---|---|---|---|---|
| `pos_csv` | 343 | 12 | 331 | 942 units, 44,312.40 USD | ✅ |
| `orders_api` | 192 | 9 | 183 | 344 units, 16,938.10 USD | ✅ |
| `inventory_db` | 211 | 5 | 206 | 18,767 units, stock value 459,221.00 | ✅ |
| `feedback_csv` | 223 | 9 | 214 | average rating 3.88 (total 830) | ✅ |
| **Sales total** | | | **514** | **1,286 units, 61,250.50 USD** | ✅ |

`etl_run_log` for the run: `dim_customer` 255 read / 255 inserted, `fact_sales` 514 / 514,
`fact_feedback` 214 / 214, `fact_inventory` 206 / 206: all `success`, 0 updated.

`reconcile_run` confirmed raw = clean + rejected and clean = loaded for every source,
and the same revenue, units, stock value and rating totals in staging and the warehouse.

### Reproduce it

Online orders and inventory need two backend settings that the default compose file
does not set, so they are added with an override file kept outside the repo:

```yaml
# %TEMP%\insightflow-acceptance.yml
services:
  backend:
    environment:
      INVENTORY_DATABASE_URL: postgresql+psycopg://${DATA_POSTGRES_USER}:${DATA_POSTGRES_PASSWORD}@data-postgres:5432/${DATA_POSTGRES_DB}
      ORDERS_JSON_PATH: /data/online_orders.json
    volumes:
      - ./data-generator/files:/data:ro
```

```powershell
docker compose down -v                      # clean start (deletes the dev data)
docker compose -f docker-compose.yml -f $env:TEMP\insightflow-acceptance.yml up -d --build
docker compose exec backend alembic upgrade head
docker compose exec backend python -m scripts.seed_dev_users
# log in as admin@amalitech.com, upload pos_sales.csv and feedback.csv, trigger a run:
#   POST /api/ingestion/uploads/pos_sales, /uploads/feedback, POST /api/ingestion/runs
# then, with $runId set to the new run:
docker exec insightflow-warehouse psql -U insightflow_wh -d insightflow_warehouse -c "SELECT COALESCE(source_name,'TOTAL') AS source, COUNT(*) AS rows, SUM(quantity) AS units, SUM(total_amount) AS revenue FROM fact_sales WHERE run_id = '$runId' GROUP BY ROLLUP(source_name) ORDER BY source;"
```

Expected output:

```
   source   | rows | units | revenue
------------+------+-------+----------
 TOTAL      |  514 |  1286 | 61250.50
 orders_api |  183 |   344 | 16938.10
 pos_csv    |  331 |   942 | 44312.40
```

Note: the worker starts before the backend's tables exist, so its first sweep logs an
error until `alembic upgrade head` has run in the backend; it recovers by itself.

## 6. Data lineage

Every warehouse fact can be traced back to the source record, the file and the run that
produced it. Each layer carries the same two keys: `run_id` and `source_record_id`.

```
fact_* (warehouse)        source_name, source_record_id, run_id, loaded_at
   │  same run_id + source_record_id
staging.clean_*           the validated values
   │
staging.raw_*             the values exactly as received (all text), ingested_at
   │                      └─ or staging.rejected_records: rule, reason, raw_payload
staging.uploaded_files    original_filename, uploaded_by, uploaded_at   (by run_id + kind)
staging.pipeline_runs     who triggered the run, when, final status
etl_run_log (warehouse)   rows read / inserted / updated per table and run
```

| Question | Answered by |
|---|---|
| Where did this fact come from? | `fact_*.source_name` + `source_record_id`, e.g. `pos_csv` / `S000069` |
| Which run loaded it, and when? | `fact_*.run_id`, `loaded_at` |
| What did the source originally say? | `staging.raw_*`, every value kept unchanged as text |
| Did validation change it? | compare `staging.clean_*` with `staging.raw_*` (fixed dates and codes) |
| Why is a record not in the warehouse? | `staging.rejected_records`: `rule`, `reason`, the original `raw_payload` |
| Which file, uploaded by whom? | `staging.uploaded_files`: `original_filename`, `uploaded_by`, `uploaded_at` |
| Did every row of the run arrive? | `etl_run_log` and `reconcile_run` (raw = clean + rejected = loaded) |

### Trace one record

POS sale `S000069` arrived with the date `08/11/2026`, which validation fixed to
`2026-11-08`. The warehouse and the app database are separate, so two queries:

```powershell
# 1. The fact in the warehouse
docker exec insightflow-warehouse psql -U insightflow_wh -d insightflow_warehouse -c "SELECT source_name, source_record_id, run_id, loaded_at, quantity, total_amount FROM fact_sales WHERE source_record_id = 'S000069';"

# 2. Its clean and raw rows, and the file it came from
docker exec insightflow-postgres psql -U insightflow -d insightflow -c "SELECT r.sale_id, r.sale_date AS raw_date, c.sale_date AS clean_date, r.ingested_at, f.original_filename, f.uploaded_by FROM staging.raw_pos_sales r JOIN staging.clean_pos_sales c USING (run_id, source_record_id) LEFT JOIN staging.uploaded_files f ON f.run_id = r.run_id AND f.kind = 'pos_sales' WHERE r.source_record_id = 'S000069';"
```

A record that never reached the warehouse, e.g. `S000086` (region `GH-XXX`):

```powershell
docker exec insightflow-postgres psql -U insightflow -d insightflow -c "SELECT source_name, source_record_id, rule, reason, raw_payload FROM staging.rejected_records WHERE source_record_id = 'S000086';"
```

### Limits (by design)

| Limit | Why | If it is ever needed |
|---|---|---|
| A fact keeps only its **latest** `run_id`: a later run that re-delivers the record re-stamps it | so "what did run X deliver?" and reconciliation stay exact; the staging tables keep every run's raw, clean and rejected rows, so the history is not lost | a `fact_load_history (run_id, target_table, source_record_id, loaded_at)` table filled by `load.py` |
| Raw rows link to a **run**, not to one uploaded file: two POS files in one run cannot be told apart row by row | the backend's `raw_*` tables have no upload id | an `upload_id` column on `raw_*` (backend) |
| `dim_customer` has no lineage columns, only `first_seen_date` | it is a dimension shared by all sources | the facts that reference the customer carry the lineage |
