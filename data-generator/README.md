# InsightFlow Data Generator

Owner: Prince Dushimimana (Data Engineer C: Data Quality & Sample Data)

The generator produces the sample data for the four sources of the
**InsightFlow Team 2 staging contract (v1)**: same source names, column names, IDs,
product codes and region codes.

## Folder layout

```
data-generator/
├── README.md                    this file
├── generator/
│   └── sample_data.py           the generator (Python standard library only)
├── reference/                   contract reference values (generated)
│   ├── products.csv             P001-P005
│   └── regions.csv              GH-ACC, GH-KUM, RW-KGL, RW-HUY
├── files/                       file sources (generated)
│   ├── pos_sales.csv            pos_csv
│   ├── online_orders.json       orders_api (served by the mock orders API)
│   └── feedback.csv             feedback_csv
├── source_db/                   inventory_db, loaded by the postgres-source service
│   ├── 01-schema.sql            the inventory table (written by hand)
│   └── 02-seed-inventory.sql    weekly stock snapshots (generated)
└── expected/                    answer keys (generated)
    ├── manifest.json            expected raw / rejected / loaded rows and totals per source
    └── injected_issues.csv      every bad row, the rule it breaks and the expected action
```

## Requirement

> Extend the generator: 500+ sales, 200+ feedback records, 90 days, 5 products, 4 regions

| Requirement | Result (seed 42) |
|---|---|
| 500+ sales | 535 raw sales rows (POS + online), **514 loaded** after validation |
| 200+ feedback | 223 raw rows, **214 loaded** after validation |
| 90 days | 2026-09-15 to 2026-12-13 (fixed dates) |
| 5 products | P001 Widget A, P002 Widget B, P003 Gadget X, P004 Gadget Y, P005 Service Pro |
| 4 regions | GH-ACC, GH-KUM, RW-KGL, RW-HUY |

The generator builds everything in memory, checks these requirements, and only then
writes the files, so a failed run never leaves bad files behind.

## Generating the data

The generated files are committed. **`git pull` is enough**: you only need to run the
generator if you change it.

```bash
python data-generator/generator/sample_data.py    # seed 42 (the team's shared dataset)
```

Fixed seed + fixed dates = identical files on every laptop, so the answer keys stay
correct. After running it, `git status` should show no changes to the generated files.

## Shared reference values (contract page 2)

| product_code | product_name | category | unit_price (USD) | unit_cost (USD) | stocked |
|---|---|---|---|---|---|
| P001 | Widget A | Widgets | 24.50 | 12.00 | yes |
| P002 | Widget B | Widgets | 35.00 | 18.00 | yes |
| P003 | Gadget X | Gadgets | 49.90 | 27.50 | yes |
| P004 | Gadget Y | Gadgets | 79.00 | 41.00 | yes |
| P005 | Service Pro | Services | 120.00 | - | **no** |

- **Service Pro** is a service: it is sold (one at a time) but has **no inventory rows**,
  so it is left out of inventory turnover (`is_stocked = false` in `dim_product`).
- **Dates:** ISO `YYYY-MM-DD`. "The last 90 days" is a **fixed** window ending
  2026-12-13; it does not move with today's date.
- **Money:** USD, 2 decimal places.
- **Channels:** `in_store` (POS) and `online` (orders API).
- **Customers:** `customer_id` 1000-9999; 300 customers, the same IDs across all sources.
- **Ratings:** whole numbers 1-5. An **empty comment is valid**.
- **Online orders:** one product per order; every order is `completed` (cancelled orders
  are out of scope unless the team decides otherwise).

## The four sources

| source_name | File / table | Columns | source_record_id |
|---|---|---|---|
| `pos_csv` | `files/pos_sales.csv` | `sale_id, sale_date, product_code, region_code, customer_id, quantity, unit_price` | `sale_id` (`S000123`) |
| `orders_api` | `files/online_orders.json` | `order_id, order_date, product_code, region_code, customer_id, quantity, unit_price, order_status` | `order_id` (`O000045`) |
| `inventory_db` | `inventory` table in `postgres-source` | `snapshot_date, product_code, region_code, stock_on_hand, unit_cost` | `snapshot_date\|product_code\|region_code` |
| `feedback_csv` | `files/feedback.csv` | `feedback_id, feedback_date, customer_id, product_code, rating, channel, comment` | `feedback_id` (`F000078`) |

Each sale exists in exactly one source (POS **or** online).

- **Orders API:** `online_orders.json` is a flat list of orders in the contract's item
  format. The mock API serves it as
  `GET /orders?page=1&page_size=100` → `{"items": [...], "page": 1, "page_size": 100, "total": 192}`.
- **Inventory:** one row per week (13 snapshots, starting 2026-09-15) for each stocked
  product (P001-P004) and region. `stock_on_hand` is the stock on `snapshot_date`.
  Deliveries arrive at the start of the week and stock always covers the loaded sales,
  so it is never negative except in the one deliberately bad row.

## Data quality rules (what `validate_run` must do)

Ingestion does no cleaning: the raw tables hold every value as received. Bad rows are
mixed with good ones on purpose. Each bad row is listed in `expected/injected_issues.csv`
with its `rule` (as in `staging.rejected_records.rule`) and its expected action:

- `reject`: write the row to `staging.rejected_records`, do not load it
- `fix`: standardise the value and load the row into the `clean_*` table

A **duplicate** (same `source_record_id` seen again in the same run) is rejected with rule
`duplicate`: the first copy is loaded, every later copy goes to `rejected_records`.

| Source | Problem | Rule | Action |
|---|---|---|---|
| pos_csv | `sale_date` as `dd/mm/yyyy` | `date_format` | fix (to ISO) |
| pos_csv | `sale_date` = `not-a-date` | `invalid_date` | reject |
| pos_csv | `quantity` = `three` | `invalid_number` | reject |
| pos_csv | empty `product_code` or `customer_id` | `missing_value` | reject |
| pos_csv | `region_code` = `GH-XXX` | `unknown_code` | reject |
| pos_csv | negative `unit_price` | `out_of_range` | reject |
| pos_csv | `product_code` with spaces / lowercase (`" p003 "`) | `code_format` | fix (trim, upper case) |
| pos_csv | same `sale_id` twice | `duplicate` | reject the second copy |
| orders_api | `region_code` **key missing** (not null): read with `.get()` | `missing_value` | reject |
| orders_api | `product_code` = `P999` | `unknown_code` | reject |
| orders_api | `quantity` = 0, `customer_id` = 123 | `out_of_range` | reject |
| orders_api | `order_date` = 2099-01-01 (after the dataset end, 2026-12-13) | `date_out_of_range` | reject |
| orders_api | lowercase `region_code` (`gh-acc`) | `code_format` | fix (upper case) |
| orders_api | same `order_id` twice | `duplicate` | reject the second copy |
| inventory_db | negative `stock_on_hand` | `out_of_range` | reject |
| inventory_db | NULL `unit_cost` | `missing_value` | reject |
| inventory_db | P005 (a service) has a stock row | `unknown_code` | reject |
| inventory_db | same snapshot twice | `duplicate` | reject the second copy |
| feedback_csv | `rating` outside 1-5 | `out_of_range` | reject |
| feedback_csv | empty `customer_id` | `missing_value` | reject |
| feedback_csv | `feedback_date` = `not-a-date` | `invalid_date` | reject |
| feedback_csv | `channel` = `in-store` or `Online` (wrong format) | `code_format` | fix (to `in_store` / `online`) |
| feedback_csv | same `feedback_id` twice | `duplicate` | reject the second copy |

General checks behind the rules: dates must parse and lie in 2026-09-15..2026-12-13;
codes must exist in `reference/`; quantities > 0; prices and costs >= 0;
`customer_id` 1000-9999; ratings 1-5.

## Reconciliation (what `reconcile_run` checks)

Contract rule, per source: **raw rows - rejected rows = rows loaded**.

| source_name | raw rows | rejected | loaded | fixed (inside loaded) | other expected totals |
|---|---|---|---|---|---|
| pos_csv | 343 | 12 | 331 | 6 | revenue 44,312.40 USD, 942 units |
| orders_api | 192 | 9 | 183 | 2 | revenue 16,938.10 USD, 344 units |
| inventory_db | 211 | 5 | 206 | 0 | P001-P004 only |
| feedback_csv | 223 | 9 | 214 | 2 | average rating 3.88 |

Warehouse totals (seed 42): **514 sales, revenue 61,250.50 USD, 1,286 units,
214 feedback, 206 inventory snapshots.** All numbers are in `expected/manifest.json`.

## Running the source database (Docker)

`inventory_db` is the `postgres-source` service in the root `docker-compose.yml`. It is a
separate container from the app database (`postgres`). Its settings are the `SOURCE_DB_*`
lines in the root `.env` (see `.env.example`). Run from the repo root:

```bash
docker compose up -d postgres-source
docker exec insightflow-source-db psql -U source_user -d insightflow_source -c "SELECT count(*) FROM inventory;"
# expected: 211 (including the deliberately bad rows)
```

| Setting | Value |
|---|---|
| Service / container | `postgres-source` / `insightflow-source-db` |
| Database / user / password | `SOURCE_DB_NAME` / `SOURCE_DB_USER` / `SOURCE_DB_PASSWORD` in the root `.env` |
| From your laptop | `localhost:5434` (`SOURCE_DB_HOST_PORT`) |
| From another service in the stack | `postgres-source:5432` |

Postgres loads `source_db/*.sql` only on the **first** start (empty volume).

## Resetting the source database

After pulling new seed files (this only affects the source database):

```bash
docker compose rm -s -f -v postgres-source
docker volume rm deg-cohort-4-insight-flow_source_data   # check the name: docker volume ls
docker compose up -d postgres-source
```

Do not use `docker compose down -v` for this: it also deletes the app database and Redis data.