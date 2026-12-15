# InsightFlow Data Generator

Owner: Prince Dushimimana (Data Engineer C: Data Quality & Sample Data)

## Folder layout

```
data-generator/
├── README.md                  this file
├── requirements.txt           Faker (pinned, so every laptop gets the same data)
├── generator/
│   └── sample_data.py         the generator
├── files/                     CSV files (generated)
│   ├── products.csv           product catalogue
│   ├── sample_sales.csv       Source 1: POS sales
│   ├── sample_feedback.csv    customer feedback
│   └── inventory.csv          weekly stock per product and region
├── source_db/                 loaded by the postgres-source service on first start
│   ├── 01-schema.sql          tables (written by hand)
│   ├── 02-seed-internal-sales.sql   Source 3: bulk business sales (generated)
│   ├── 03-seed-online-orders.sql    Source 2: online orders (generated)
│   └── 04-seed-customers.sql        Source 3: customer master / CRM (generated)
└── expected/                  answer keys (generated)
    ├── manifest.json          expected counts and revenue per source
    └── injected_issues.csv    every bad record + expected action
```

## Requirement

> Extend the generator: 500+ sales, 200+ feedback records, 90 days, 5 products, 4 regions

| Requirement | Result (seed 42) |
|---|---|
| 500+ sales | 557 rows in the sources, **534 valid** after cleaning |
| 200+ feedback | 223 rows, **214 valid** after cleaning |
| 90 days | 2026-09-15 to 2026-12-13 (fixed dates) |
| 5 products | Samsung Galaxy A15, Tecno Spark 20, HP 250 G9 Laptop, JBL Flip 6 Speaker, Anker PowerCore 20000 |
| 4 regions | Ghana-Accra, Ghana-Kumasi, Rwanda-Kigali, Rwanda-Huye |

The generator builds everything in memory, checks these requirements, and only then
writes the files, so a failed run never leaves bad files behind.

## Generating the data

The generated files are committed. **`git pull` is enough**: you only need to run the
generator if you change it.

```bash
pip install -r data-generator/requirements.txt
python data-generator/generator/sample_data.py    # seed 42 (the team's shared dataset)
```

Fixed seed + fixed dates + pinned Faker version = identical files on every laptop.
After running it, `git status` should show no changes to the generated files.

## Reference data

- **Products:** 5 real products sold by an electronics retailer (`files/products.csv`).
  Prices are approximate list prices in **USD**. All products are physical goods, so all
  of them have stock in `inventory.csv`.
- **Customers:** 300 customers made with Faker: 260 individuals (Ghanaian names from the
  `tw_GH` locale, Rwandan names from a list of common names, since Faker has no Kinyarwanda
  locale) and 40 businesses. Emails use the reserved `example.com` domain, so none is a real
  inbox; phone numbers use the +233 (Ghana) and +250 (Rwanda) formats but are random.
  Individuals buy in store and online; businesses place the bulk orders.
- **Dates and time zones:** online `ordered_at` is **UTC**; the ETL uses the UTC date for
  online orders. POS and internal dates are business dates as recorded by the store.
- **Order status:** every online order is `completed`. Cancelled orders are out of scope
  unless the team decides otherwise.

## Where the data goes (one dataset, split, no overlap)

| Source | What it represents | Stored in | Read by the pipeline via |
|---|---|---|---|
| 1. POS | 300 in-store sales (`POS-0001`...), individuals | `files/sample_sales.csv` | file (CSV ingestion) |
| 2. Online store | 150 web orders (`ON-0001`...), nested JSON, individuals | `online_store.orders` (JSONB) in `postgres-source` | **mock REST API only** |
| 3. Internal DB | 100 bulk sales (`DB-0001`...), businesses, 10% bulk discount | `internal_sales` in `postgres-source` | SQL (database connector) |
| 3. Internal DB | 300 customers (CRM) | `customers` in `postgres-source` | SQL (database connector) |

Each sale exists in exactly one source, so the warehouse total is the sum of the three.
The pipeline must **not** read `online_store.orders` directly, only through the API,
or online sales would be counted twice.

Other files:

| File | Rows | Used for |
|---|---|---|
| `files/products.csv` | 5 | product dimension |
| `files/sample_feedback.csv` | 223 | customer satisfaction; each record has the `sale_ref` it is about |
| `files/inventory.csv` | 260 | inventory turnover (13 weekly rows x 5 products x 4 regions) |
| `expected/injected_issues.csv` | 53 | answer key: every bad record and the expected action |
| `expected/manifest.json` | - | answer key: expected counts and revenue per source |

## Field formats per source

| Field | POS CSV | Online API (JSON) | Internal DB |
|---|---|---|---|
| id | `sale_id` | `order_id` | `sale_ref` |
| date | `date` (`YYYY-MM-DD` text) | `ordered_at` (ISO 8601, UTC) | `sale_date` (DATE) |
| product | `product` | `item.name` (+ `item.sku`) | `product_name` |
| region | `region` | `shipping_region` | `region` |
| quantity | `quantity` | `item.qty` | `quantity` |
| unit price | `unit_price` | `item.price` | `unit_price` |
| customer | `customer_id` | `customer.id` (+ `name`, `email`) | `customer_id` |
| total | `total` | `order_total` | (not stored: quantity x unit_price) |

- **Customers:** `customer_id, customer_name, segment (Individual/Business), email, phone, region, signup_date`.
- **Feedback:** `feedback_id, sale_ref, date, customer_id, product, rating (1-5), channel, comment`.
  An **empty comment is valid**.
- **Inventory:** `snapshot_date, product, region, opening_stock, units_received, units_sold, closing_stock`.
  - `opening_stock`: stock at the start of the week
  - `units_received`: delivered at the **start** of the week, before that week's sales
  - `units_sold`: the valid sales of that week (all sources)
  - `closing_stock = opening_stock + units_received - units_sold`, never negative;
    it is the next week's `opening_stock`

## Data quality rules (expected actions)

| Action | Meaning |
|---|---|
| `reject` | record cannot be trusted; write it to the rejected-record log, do not load |
| `fix` | standardise and load |
| `drop_duplicate` | keep the first copy, drop the rest, log the drop |

Standardising product names: trim, then match **case-insensitively** to `products.csv`
(title case would break names such as "HP" and "JBL").

| Source | Issue | Action |
|---|---|---|
| POS CSV | `dd/mm/yyyy` date | fix (to ISO) |
| POS CSV | unparseable date (`not-a-date`) | reject |
| POS CSV | quantity is text (`three`) | reject |
| POS CSV | missing product | reject |
| POS CSV | untidy product name (`"  tecno spark 20 "`) | fix (catalogue name) |
| POS CSV | missing total | fix (quantity x unit_price) |
| POS CSV | exact duplicate row | drop_duplicate |
| Online API | `shipping_region` key **missing** (not null): read it with `.get()` | reject |
| Online API | unknown product (`iPhone 15 Pro`) | reject |
| Online API | missing customer id | reject |
| Online API | `order_total` != qty x price | fix (trust qty x price) |
| Online API | lowercase region | fix |
| Online API | same `order_id` twice | drop_duplicate |
| Internal DB | NULL product / NULL region | reject |
| Internal DB | negative quantity | reject |
| Internal DB | date after the dataset end (`END_DATE`, 2026-12-13); the test record uses 2099-01-01 | reject |
| Internal DB | region with trailing spaces | fix |
| Internal DB | duplicate `sale_ref` | drop_duplicate |
| Customers | email without `@` | fix (set email to NULL, keep the customer) |
| Customers | untidy name (`"  MARY ASANTE "`) | fix (trim, title case) |
| Customers | duplicate `customer_id` | drop_duplicate |
| Feedback | rating outside 1-5 | reject |
| Feedback | missing customer id | reject |
| Feedback | unparseable date | reject |
| Feedback | product in wrong case | fix (catalogue name) |
| Feedback | exact duplicate row | drop_duplicate |

The `detail` column of `injected_issues.csv` holds the raw bad value, exactly as written
in the source (including spaces).

## Reconciliation

After each ETL run, compare the warehouse with `expected/manifest.json`:

- per source: `rows_in_source` = loaded + rejected + duplicates dropped
- per source: loaded rows = `expected_valid_rows`, revenue = `expected_revenue`
- warehouse total (seed 42): **534 sales, revenue 398,285.00 USD, 2,526 units, 300 customers**

If a number differs, `expected/injected_issues.csv` shows which records should have been
rejected, fixed or dropped.

## Running the source database (Docker)

The source database is the `postgres-source` service in the root `docker-compose.yml`.
It is a separate container from the app database (`postgres`), so source data and app
data never mix. Its settings are the `SOURCE_DB_*` lines in the root `.env`
(see `.env.example`). Run everything from the repo root.

```bash
docker compose up -d postgres-source
docker exec insightflow-source-db psql -U source_user -d insightflow_source -c "SELECT count(*) FROM internal_sales;"
# expected: internal_sales 102, customers 302, online_store.orders 152 (including deliberate duplicates)
```

| Setting | Value |
|---|---|
| Service / container | `postgres-source` / `insightflow-source-db` |
| Database / user / password | `SOURCE_DB_NAME` / `SOURCE_DB_USER` / `SOURCE_DB_PASSWORD` in the root `.env` |
| From your laptop | `localhost:5434` (`SOURCE_DB_HOST_PORT`) |
| From another service in the stack (e.g. backend) | `postgres-source:5432` |

If a `.env` has no `SOURCE_DB_*` lines, the service still starts: it uses `source_user`,
`insightflow_source`, port 5434 and the `POSTGRES_PASSWORD`. Nothing depends on this
service, so `postgres`, `redis` and `backend` behave exactly as before.

Postgres loads `source_db/*.sql` only on the **first** start (empty volume).

## Resetting the source database

After pulling new seed files (this only affects the source database, not the app database):

```bash
docker compose rm -s -f -v postgres-source
docker volume rm deg-cohort-4-insight-flow_source_data   # check the name: docker volume ls
docker compose up -d postgres-source
```

Do not use `docker compose down -v` for this: it also deletes the app database and Redis data.