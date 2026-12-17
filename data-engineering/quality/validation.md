# Data Quality — InsightFlow

Owner: Prince Dushimimana (Data Engineer C — data quality and sample data)

This page explains how InsightFlow makes sure the data on the dashboards can be trusted:
which rows are accepted, fixed or rejected, where the results are stored, how to count
them for **any** pipeline run (the generated sample or a CSV an admin uploads later),
and how the final reconciliation checks that nothing was lost.

---

## 1. Where data quality happens in a run

```
Admin triggers a run
   │
   ▼
1. Ingestion (backend, Aline)        sources ──► staging.raw_*            status: ingested
   │                                 every value stored as TEXT, exactly as received
   ▼
2. Validation (backend, Prince)      raw_* ──► clean_*  (good and fixed rows)
   │   validate_run                       └──► rejected_records (bad rows + reason)
   │                                                                      status: validated
   ▼
3. Load (ETL worker, David)          clean_* ──► warehouse (facts and dimensions)
   │   run_pipeline                                                      status: loaded
   ▼
4. Reconciliation (Prince)           raw = clean + rejected, clean = warehouse,
       reconcile_run                 totals match                        status: reconciled
                                     (any problem in any step)           status: failed
```

| Part | Code | What it does |
|---|---|---|
| Sample data | `data-generator/` | Builds the 4 test sources with known problems inside |
| Validation | `backend/app/services/validation.py` | Checks every raw row; writes clean rows and rejected rows |
| Reconciliation | `data-engineering/quality/reconcile.py` | Checks that the warehouse matches the sources |

The 4 sources (staging contract):

| Source name | What it is | Raw table | Clean table | Warehouse table |
|---|---|---|---|---|
| `pos_csv` | In-store sales (CSV) | `raw_pos_sales` | `clean_pos_sales` | `fact_sales` |
| `orders_api` | Online orders (JSON / REST API) | `raw_online_orders` | `clean_online_orders` | `fact_sales` |
| `inventory_db` | Stock snapshots (source database) | `raw_inventory` | `clean_inventory` | `fact_inventory` |
| `feedback_csv` | Customer feedback (CSV) | `raw_feedback` | `clean_feedback` | `fact_feedback` |

---

## 2. Validation rules

Every raw row is checked column by column. It stops at the **first** problem.

### Rows that are rejected

A rejected row is **not** loaded. It is saved in `staging.rejected_records` with the rule,
the reason and the original row unchanged.

| Rule | Meaning | Example |
|---|---|---|
| `missing_value` | A required value is empty | `product_code` is blank |
| `invalid_number` | Not a number | `quantity` = `three` |
| `invalid_date` | Not a real date | `sale_date` = `2026-02-30` |
| `date_out_of_range` | Date outside the allowed window (see section 6) | `2099-01-01` |
| `unknown_code` | Product, region, channel or order status not in the reference list | `P999`, `GH-XXX`, `phone`, `cancelled` |
| `out_of_range` | Number too small or too big | rating `7`, quantity `0`, negative price, customer id `123` |
| `duplicate` | Same ID already seen in the **same run** (the first copy is kept) | `S000045` twice |

### Rows that are fixed (kept)

| Rule | Fix | Example |
|---|---|---|
| `date_format` | `dd/mm/yyyy` → ISO `yyyy-mm-dd` | `02/11/2026` → `2026-11-02` |
| `code_format` | Spaces removed, upper case | ` p003 ` → `P003`, `rw-kgl` → `RW-KGL` |
| `code_format` | Channel standardised | `in-store` → `in_store`, `Online` → `online` |

An empty feedback **comment** is allowed and stored as `NULL`.

### Reference values

| Item | Allowed values |
|---|---|
| Products | `P001`–`P005` (`P005` Service Pro is a service: never in inventory) |
| Regions | `GH-ACC`, `GH-KUM`, `RW-KGL`, `RW-HUY` |
| Channels (feedback) | `in_store`, `online` |
| Order status | `completed` |
| Customer id | 1000–9999 |
| Rating | 1–5 |
| Quantity | 1 or more · Stock on hand: 0 or more |
| Money | 0 to 99,999,999.99 (rounded to cents) |
| Whole numbers | up to 2,147,483,647 |
| Dates | 2026-09-15 to 2026-12-13 |

### Duplicates across runs

Duplicates are only rejected **inside one run**. If a later run (for example a new CSV)
contains a sale ID that an earlier run already loaded, it is not rejected: the warehouse
**updates** that sale with the newer values and stamps it with the newer run.

---

## 3. Where the results are stored

Every row keeps its `run_id`, so the results of each run are kept separately.

| Table | What is in it |
|---|---|
| `staging.pipeline_runs` | One row per run: status, raw row counts per source (`pos_sales_rows`, `online_orders_rows`, `inventory_rows`, `feedback_rows`), `error_message` |
| `staging.clean_*` | Good and fixed rows, typed (dates, numbers) |
| `staging.rejected_records` | `run_id`, `source_name`, `source_record_id`, `rule`, `reason`, `raw_payload` (the original row, JSON), `rejected_at` |
| warehouse `etl_run_log` | Per run and table: load status, rows read / inserted / updated |

---

## 4. Counting clean and rejected rows for any run

These queries work for **every** run: the generated sample, and any CSV an admin uploads
later. You do not need the generator's expected numbers to check a new upload: the counts
come straight from the tables. Run them on the **staging** database.

Replace `:run` with the run id, or use the latest run as in query 1.

**1. The latest runs**
```sql
SELECT run_id, status, started_at, pos_sales_rows, online_orders_rows,
       inventory_rows, feedback_rows, error_message
FROM staging.pipeline_runs
ORDER BY started_at DESC
LIMIT 5;
```

**2. Received, clean and rejected rows per source for one run**
```sql
SELECT s.source_name,
       s.received,
       s.clean,
       COALESCE(r.rejected, 0)                       AS rejected,
       s.received - s.clean - COALESCE(r.rejected, 0) AS difference  -- must be 0
FROM (
          SELECT 'pos_csv' AS source_name,
                 (SELECT COUNT(*) FROM staging.raw_pos_sales     WHERE run_id = :run) AS received,
                 (SELECT COUNT(*) FROM staging.clean_pos_sales   WHERE run_id = :run) AS clean
    UNION ALL SELECT 'orders_api',
                 (SELECT COUNT(*) FROM staging.raw_online_orders   WHERE run_id = :run),
                 (SELECT COUNT(*) FROM staging.clean_online_orders WHERE run_id = :run)
    UNION ALL SELECT 'inventory_db',
                 (SELECT COUNT(*) FROM staging.raw_inventory   WHERE run_id = :run),
                 (SELECT COUNT(*) FROM staging.clean_inventory WHERE run_id = :run)
    UNION ALL SELECT 'feedback_csv',
                 (SELECT COUNT(*) FROM staging.raw_feedback   WHERE run_id = :run),
                 (SELECT COUNT(*) FROM staging.clean_feedback WHERE run_id = :run)
) s
LEFT JOIN (
    SELECT source_name, COUNT(*) AS rejected
    FROM staging.rejected_records
    WHERE run_id = :run
    GROUP BY source_name
) r ON r.source_name = s.source_name
ORDER BY s.source_name;
```

**3. Total clean and rejected rows for one run**
```sql
SELECT
    (SELECT COUNT(*) FROM staging.clean_pos_sales     WHERE run_id = :run)
  + (SELECT COUNT(*) FROM staging.clean_online_orders WHERE run_id = :run)
  + (SELECT COUNT(*) FROM staging.clean_inventory     WHERE run_id = :run)
  + (SELECT COUNT(*) FROM staging.clean_feedback      WHERE run_id = :run) AS total_clean,
    (SELECT COUNT(*) FROM staging.rejected_records    WHERE run_id = :run) AS total_rejected;
```

**4. Why rows were rejected (per source and rule)**
```sql
SELECT source_name, rule, COUNT(*) AS rows
FROM staging.rejected_records
WHERE run_id = :run
GROUP BY source_name, rule
ORDER BY source_name, rows DESC;
```

**5. The rejected rows themselves (to show an admin what to correct)**
```sql
SELECT source_name, source_record_id, rule, reason, raw_payload
FROM staging.rejected_records
WHERE run_id = :run
ORDER BY source_name, source_record_id;
```

**6. Sales revenue and units of the clean data for one run** (compare with the dashboard)
```sql
SELECT 'pos_csv' AS source, COUNT(*) AS sales, SUM(quantity) AS units,
       SUM(quantity * unit_price) AS revenue
FROM staging.clean_pos_sales WHERE run_id = :run
UNION ALL
SELECT 'orders_api', COUNT(*), SUM(quantity), SUM(quantity * unit_price)
FROM staging.clean_online_orders WHERE run_id = :run;
```

How to run them with Docker (PowerShell), example for query 4 on the latest run:
```powershell
docker compose exec postgres psql -U insightflow -d insightflow -c "SELECT source_name, rule, COUNT(*) FROM staging.rejected_records WHERE run_id = (SELECT run_id FROM staging.pipeline_runs ORDER BY started_at DESC LIMIT 1) GROUP BY 1, 2 ORDER BY 1, 3 DESC;"
```
(Use the service, user and database names from the root `docker-compose.yml` and `.env`.)

---

## 5. Reconciliation (`reconcile_run`)

The ETL worker calls `reconcile_run(run_id)` after the warehouse load. For each source it checks:

| Check | Rule |
|---|---|
| Rows received | raw = clean + rejected |
| Rows loaded | clean rows = rows in the warehouse for that run and source |
| Sales totals | revenue (quantity × unit price) and units sold: clean = warehouse |
| Inventory totals | stock value (stock × unit cost) and stock units: clean = warehouse |
| Feedback totals | sum of ratings: clean = warehouse |
| Load log | every table in `etl_run_log` for the run is `success` |

- Everything matches → returns nothing; the worker sets the run to `reconciled`.
- Anything differs → raises `ReconciliationError`; the worker sets `failed` and saves
  the message in `pipeline_runs.error_message`. The message lists every difference in plain
  words (no SQL, no host names), for example:
  `Totals do not match: POS sales: 331 clean rows but 330 in the warehouse`
- A database that cannot be read → `failed` with
  `Could not read the staging or warehouse database to check the totals`
  (technical details go to the worker log only).

Note: by the time reconciliation runs, the rows are already in the warehouse. A `failed`
run means "the numbers of this run are not confirmed": check the message, fix the cause
and run again.

---

## 6. Admin uploads a new CSV

Admins can upload **POS sales** and **feedback** CSV files (`POST /uploads/pos_sales`,
`POST /uploads/feedback`). The file waits until the next run, then goes through the
same steps as the sample data: ingestion → validation → load → reconciliation.

**Required columns** (any order, extra columns ignored; max 10 MB, 100,000 rows):

| Upload | Columns |
|---|---|
| POS sales | `sale_id, sale_date, product_code, region_code, customer_id, quantity, unit_price` |
| Feedback | `feedback_id, feedback_date, customer_id, product_code, rating, channel, comment` |

Example rows:
```
sale_id,sale_date,product_code,region_code,customer_id,quantity,unit_price
S000900,2026-12-10,P003,RW-KGL,4821,2,49.90

feedback_id,feedback_date,customer_id,product_code,rating,channel,comment
F000900,2026-12-10,4821,P003,5,online,Fast delivery
```

**After the run**, check the results with the queries in section 4 (query 2 for the counts,
query 5 for the rejected rows). The counts in `pipeline_runs` show how many rows each source
delivered; `rejected_records` shows exactly which rows of the file were refused and why.

**Things to know before uploading:**
- Dates must be between **2026-09-15 and 2026-12-13** (the sample data's 90-day window).
  A row with a later date is rejected as `date_out_of_range`.
- Product and region codes must be from the reference list; customer ids 1000–9999.
- A file only becomes a new run's data when a run is triggered; the run also reads the
  other sources (orders and inventory) again.

---

## 7. Expected results for the generated sample data

Only for the generator's data (`data-generator/`, seed 42). The answer keys are
`data-generator/expected/manifest.json` and `data-generator/expected/injected_issues.csv`
(45 planted problems: 35 rejected, including 10 duplicates, and 10 fixed).

| Source | Received | Rejected | Clean | Fixed |
|---|---|---|---|---|
| `pos_csv` | 343 | 12 | 331 | 6 |
| `orders_api` | 192 | 9 | 183 | 2 |
| `inventory_db` | 211 | 5 | 206 | 0 |
| `feedback_csv` | 223 | 9 | 214 | 2 |
| **Total** | **969** | **35** | **934** | **10** |

| Total | Value |
|---|---|
| Sales rows (POS + online) | 514 |
| Revenue | 61,250.50 (POS 44,312.40 + online 16,938.10) |
| Units sold | 1,286 (POS 942 + online 344) |
| Feedback rows / average rating | 214 / 3.88 |
| Inventory snapshots | 206 |

---

## 8. Tests

| Tests | Where | Needs |
|---|---|---|
| Validation rules and full sample vs answer keys | `backend/tests/test_validation.py` | nothing (in-memory database) |
| Reconciliation and the worker's run flow | `tests/quality/` | local Postgres, same setup as `tests/etl` |

Run the reconciliation tests (PowerShell, repo root, a throwaway Postgres on port 5499):
```powershell
docker run -d --name quality-test-db -e POSTGRES_USER=insightflow -e POSTGRES_PASSWORD=test -p 5499:5432 postgres:16
docker exec quality-test-db createdb -U insightflow insightflow_staging
docker exec quality-test-db createdb -U insightflow insightflow_warehouse
$env:STAGING_DATABASE_URL="postgresql+psycopg2://insightflow:test@localhost:5499/insightflow_staging"
$env:WAREHOUSE_DATABASE_URL="postgresql+psycopg2://insightflow:test@localhost:5499/insightflow_warehouse"
cd data-engineering\warehouse; alembic upgrade head; cd ..\..
pytest tests/quality tests/etl
docker rm -f quality-test-db
```