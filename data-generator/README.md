# InsightFlow Data Generator

Owner: Prince Dushimimana (Data Engineer C: Data Quality & Sample Data)

## Folder layout

```
data-generator/
├── README.md                 this file
├── docker-compose.yml        the source database (postgres-source)
├── generator/
│   └── sample_data.py        the generator (run this)
├── files/                    CSV files (generated)
│   ├── sample_sales.csv      Source 1: POS sales
│   ├── sample_feedback.csv   customer feedback
│   └── inventory.csv         weekly stock levels
├── source_db/                blueprint for the postgres-source container
│   ├── 01-schema.sql         tables (written by hand)
│   ├── 02-seed-internal-sales.sql   Source 3 (generated)
│   └── 03-seed-online-orders.sql    Source 2 (generated)
└── expected/                 answer keys (generated)
    ├── manifest.json         expected counts and revenue per source
    └── injected_issues.csv   every bad record + expected action
```

## Requirement

> Extend the generator: 500+ sales, 200+ feedback records, 90 days, 5 products, 4 regions

| Requirement | Result (seed 42) |
|---|---|
| 500+ sales | 557 rows in the sources, **534 valid** after cleaning |
| 200+ feedback | 223 rows, **214 valid** after cleaning |
| 90 days | 2026-09-15 to 2026-12-13 (fixed dates) |
| 5 products | Widget A, Widget B, Gadget X, Gadget Y, Service Pro |
| 4 regions | Ghana-Accra, Ghana-Kumasi, Rwanda-Kigali, Rwanda-Huye |

The generator checks these with `assert`s, so a future change cannot silently break them.

## How to generate

```bash
python data-generator/generator/sample_data.py    # seed 42 (the team's shared dataset)
```

Only the Python standard library is used: nothing to install.

Fixed seed + fixed dates = the same files on every laptop. The generated files are
committed to Git, so teammates do not need to run the generator; `git pull` is enough.
Only run it again when the data design changes, then commit the new files.

## Where the data goes (one dataset, split, no overlap)

| Source | What it represents | Stored in | Read by the pipeline via |
|---|---|---|---|
| 1. POS | 300 in-store sales (`POS-0001`...) | `files/sample_sales.csv` | file (CSV ingestion) |
| 2. Online store | 150 web orders (`ON-0001`...), nested JSON | `online_store.orders` (JSONB) in `postgres-source`, seeded by `source_db/03-seed-online-orders.sql` | **mock REST API only** |
| 3. Internal DB | 100 bulk/corporate sales (`DB-0001`...), 10% bulk discount | `internal_sales` in `postgres-source`, seeded by `source_db/02-seed-internal-sales.sql` | SQL (database connector) |

Each sale exists in exactly one source, so the warehouse total is the sum of the three.
The pipeline must **not** read `online_store.orders` directly, only through the API,
or online sales would be counted twice.

Other files:

| File | Rows | Used for |
|---|---|---|
| `files/sample_feedback.csv` | 223 | customer satisfaction (linked to real valid sales) |
| `files/inventory.csv` | 260 | inventory turnover (13 weekly snapshots x 5 products x 4 regions) |
| `expected/injected_issues.csv` | 47 | answer key: every bad record and the expected action |
| `expected/manifest.json` | - | answer key: expected counts and revenue per source |

## Field formats per source

| Field | POS CSV | Online API (JSON) | Internal DB |
|---|---|---|---|
| id | `sale_id` | `order_id` | `sale_ref` |
| date | `date` (`YYYY-MM-DD` text) | `ordered_at` (ISO 8601 UTC) | `sale_date` (DATE) |
| product | `product` | `item.name` (+ `item.sku`) | `product_name` |
| region | `region` | `shipping_region` | `region` |
| quantity | `quantity` | `item.qty` | `quantity` |
| unit price | `unit_price` | `item.price` | `unit_price` |
| customer | `customer_id` | `customer.id` | `customer_id` |
| total | `total` | `order_total` | (not stored: quantity x unit_price) |

Feedback columns: `feedback_id, date, customer_id, product, rating (1-5), channel, comment`.
Inventory columns: `snapshot_date, product, region, stock_on_hand, units_received`.

## Data quality rules (expected actions)

| Action | Meaning |
|---|---|
| `reject` | record cannot be trusted; write it to the rejected-record log, do not load |
| `fix` | standardise and load (trim/title-case names, ISO dates, recompute totals) |
| `drop_duplicate` | keep the first copy, drop the rest, log the drop |

| Source | Issue | Action |
|---|---|---|
| POS CSV | `dd/mm/yyyy` date | fix |
| POS CSV | unparseable date (`not-a-date`) | reject |
| POS CSV | quantity is text (`three`) | reject |
| POS CSV | missing product | reject |
| POS CSV | untidy product name (`"  widget a "`) | fix |
| POS CSV | missing total | fix (quantity x unit_price) |
| POS CSV | exact duplicate row | drop_duplicate |
| Online API | missing `shipping_region` | reject |
| Online API | unknown product (`Gizmo Z`) | reject |
| Online API | missing customer id | reject |
| Online API | `order_total` != qty x price | fix (trust qty x price) |
| Online API | lowercase region | fix |
| Online API | same `order_id` twice | drop_duplicate |
| Internal DB | NULL product / NULL region | reject |
| Internal DB | negative quantity | reject |
| Internal DB | future date | reject |
| Internal DB | region with trailing spaces | fix |
| Internal DB | duplicate `sale_ref` | drop_duplicate |
| Feedback | rating outside 1-5 | reject |
| Feedback | missing customer id | reject |
| Feedback | unparseable date | reject |
| Feedback | product in wrong case | fix |
| Feedback | exact duplicate row | drop_duplicate |

## Reconciliation

After each ETL run, compare the warehouse with `expected/manifest.json`:

- per source: `rows_in_source` = loaded + rejected + duplicates dropped
- per source: loaded rows = `expected_valid_rows`, revenue = `expected_revenue`
- warehouse total: 534 sales, revenue 262,870.50, 4,330 units (seed 42)

If a number differs, `expected/injected_issues.csv` shows which records should have been
rejected, fixed or dropped.

## Running the source database (Docker)

The source database has its own compose file, `data-generator/docker-compose.yml`, so the
root `docker-compose.yml` is not changed. Run everything from the repo root.

```bash
python data-generator/generator/sample_data.py              # 1. generate first
docker compose -f data-generator/docker-compose.yml up -d   # 2. start postgres-source
docker exec insightflow-source-db psql -U source_user -d insightflow_source -c "SELECT count(*) FROM internal_sales;"
# expected: 102 (100 sales + 2 deliberate duplicates); online_store.orders: 152
```

| Setting | Value |
|---|---|
| Container | `insightflow-source-db` |
| Database | `insightflow_source` |
| User / password | from `data-generator/.env` (copy `data-generator/.env.example`) |
| From your laptop | `localhost:5434` |
| From another container on the same Docker network | `postgres-source:5432` |

Postgres runs `source_db/*.sql` only on the **first** start (empty volume). Always run the
generator before the first `up`.

## Resetting the source database

After pulling new seed files (this only affects the source database):

```bash
docker compose -f data-generator/docker-compose.yml down -v
docker compose -f data-generator/docker-compose.yml up -d
```

## For the team

To start the source database together with the rest of the stack, the root
`docker-compose.yml` can later add `include: [data-generator/docker-compose.yml]`.
That is a team decision (DevOps); until then the root file is untouched.