-- Test fixture: a LOCAL stand-in for the staging.clean_* tables (staging contract v1).
-- The real tables belong to Aline (schema) and Prince (validate_run). This file lets the
-- ETL be built and tested before they exist. Columns and types follow the contract.
--
-- Rows are real GOOD rows from Prince's generator (seed 42), already cleaned
-- (S000099 had product_code ' p003 ', fixed to 'P003').
--   run 1111...: 4 POS sales, 3 online orders, 3 inventory snapshots, 3 feedback
--   run 2222...: 1 POS sale (proves the ETL reads one run only)
-- staging.pipeline_runs mirrors Aline's table (backend migration), so the ETL worker can
-- set run statuses: run 1111 is 'ingested' (waiting for the worker), run 2222 is finished.
--
-- Run (PowerShell, repo root):
--   Get-Content tests\etl\fixtures\clean_staging.sql | docker exec -i insightflow-wh-local psql -U insightflow_wh -d insightflow_staging
-- Safe to run again: it drops and rebuilds the staging schema.

DROP SCHEMA IF EXISTS staging CASCADE;
CREATE SCHEMA staging;

-- ---------- run status (owned by the backend; the worker updates it from 'validated') ----------
-- Same columns as Aline's PipelineRun model. Not copied: the foreign key to users and the
-- foreign keys from the clean tables (the tests insert extra runs without a users table).
CREATE TABLE staging.pipeline_runs (
    run_id             UUID        PRIMARY KEY,
    status             VARCHAR(20) NOT NULL DEFAULT 'running'
        CHECK (status IN ('running', 'ingested', 'validated', 'loaded', 'reconciled', 'failed')),
    triggered_by       INTEGER,
    started_at         TIMESTAMPTZ NOT NULL DEFAULT now(),
    finished_at        TIMESTAMPTZ,
    pos_sales_rows     INTEGER,
    online_orders_rows INTEGER,
    feedback_rows      INTEGER,
    inventory_rows     INTEGER,
    error_message      TEXT
);
-- At most one active run at a time (same rule as the backend).
CREATE UNIQUE INDEX uq_pipeline_runs_one_active ON staging.pipeline_runs ((1))
    WHERE status IN ('running', 'ingested', 'validated', 'loaded');

-- ---------- clean tables: 4 metadata columns + typed business columns ----------
CREATE TABLE staging.clean_pos_sales (
    run_id           UUID        NOT NULL,
    source_name      TEXT        NOT NULL DEFAULT 'pos_csv',
    source_record_id TEXT        NOT NULL,
    ingested_at      TIMESTAMPTZ NOT NULL DEFAULT now(),
    sale_id          TEXT        NOT NULL,
    sale_date        DATE        NOT NULL,
    product_code     TEXT        NOT NULL,
    region_code      TEXT        NOT NULL,
    customer_id      INTEGER     NOT NULL,
    quantity         INTEGER     NOT NULL,
    unit_price       NUMERIC(10, 2) NOT NULL,
    UNIQUE (run_id, sale_id)
);

CREATE TABLE staging.clean_online_orders (
    run_id           UUID        NOT NULL,
    source_name      TEXT        NOT NULL DEFAULT 'orders_api',
    source_record_id TEXT        NOT NULL,
    ingested_at      TIMESTAMPTZ NOT NULL DEFAULT now(),
    order_id         TEXT        NOT NULL,
    order_date       DATE        NOT NULL,
    product_code     TEXT        NOT NULL,
    region_code      TEXT        NOT NULL,
    customer_id      INTEGER     NOT NULL,
    quantity         INTEGER     NOT NULL,
    unit_price       NUMERIC(10, 2) NOT NULL,
    order_status     TEXT        NOT NULL,
    UNIQUE (run_id, order_id)
);

CREATE TABLE staging.clean_inventory (
    run_id           UUID        NOT NULL,
    source_name      TEXT        NOT NULL DEFAULT 'inventory_db',
    source_record_id TEXT        NOT NULL,
    ingested_at      TIMESTAMPTZ NOT NULL DEFAULT now(),
    snapshot_date    DATE        NOT NULL,
    product_code     TEXT        NOT NULL,
    region_code      TEXT        NOT NULL,
    stock_on_hand    INTEGER     NOT NULL,
    unit_cost        NUMERIC(10, 2) NOT NULL,
    UNIQUE (run_id, snapshot_date, product_code, region_code)
);

CREATE TABLE staging.clean_feedback (
    run_id           UUID        NOT NULL,
    source_name      TEXT        NOT NULL DEFAULT 'feedback_csv',
    source_record_id TEXT        NOT NULL,
    ingested_at      TIMESTAMPTZ NOT NULL DEFAULT now(),
    feedback_id      TEXT        NOT NULL,
    feedback_date    DATE        NOT NULL,
    customer_id      INTEGER     NOT NULL,
    product_code     TEXT        NOT NULL,
    rating           SMALLINT    NOT NULL CHECK (rating BETWEEN 1 AND 5),
    channel          TEXT        NOT NULL,
    comment          TEXT,                      -- an empty comment is valid (NULL)
    UNIQUE (run_id, feedback_id)
);

-- ---------- test rows ----------
INSERT INTO staging.pipeline_runs (run_id, status, finished_at) VALUES
    ('11111111-1111-1111-1111-111111111111', 'ingested', NULL),
    ('22222222-2222-2222-2222-222222222222', 'reconciled', now());

INSERT INTO staging.clean_pos_sales
    (run_id, source_record_id, sale_id, sale_date, product_code, region_code, customer_id, quantity, unit_price)
VALUES
    ('11111111-1111-1111-1111-111111111111', 'S000067', 'S000067', '2026-11-26', 'P003', 'GH-KUM', 4814, 5, 49.90),
    ('11111111-1111-1111-1111-111111111111', 'S000144', 'S000144', '2026-10-18', 'P001', 'GH-KUM', 3724, 3, 24.50),
    ('11111111-1111-1111-1111-111111111111', 'S000125', 'S000125', '2026-10-18', 'P002', 'RW-KGL', 2139, 3, 35.00),
    ('11111111-1111-1111-1111-111111111111', 'S000099', 'S000099', '2026-11-22', 'P003', 'RW-KGL', 1488, 4, 49.90),
    ('22222222-2222-2222-2222-222222222222', 'S000073', 'S000073', '2026-11-19', 'P003', 'RW-KGL', 8508, 2, 49.90);

INSERT INTO staging.clean_online_orders
    (run_id, source_record_id, order_id, order_date, product_code, region_code, customer_id, quantity, unit_price, order_status)
VALUES
    ('11111111-1111-1111-1111-111111111111', 'O000003', 'O000003', '2026-09-15', 'P003', 'RW-KGL', 1152, 1, 49.90, 'completed'),
    ('11111111-1111-1111-1111-111111111111', 'O000104', 'O000104', '2026-09-15', 'P003', 'GH-KUM', 2588, 1, 49.90, 'completed'),
    ('11111111-1111-1111-1111-111111111111', 'O000147', 'O000147', '2026-09-15', 'P005', 'RW-KGL', 5333, 1, 120.00, 'completed');

INSERT INTO staging.clean_inventory
    (run_id, source_record_id, snapshot_date, product_code, region_code, stock_on_hand, unit_cost)
VALUES
    ('11111111-1111-1111-1111-111111111111', '2026-09-15|P001|GH-ACC', '2026-09-15', 'P001', 'GH-ACC', 120, 12.00),
    ('11111111-1111-1111-1111-111111111111', '2026-09-15|P001|GH-KUM', '2026-09-15', 'P001', 'GH-KUM', 120, 12.00),
    ('11111111-1111-1111-1111-111111111111', '2026-09-22|P001|GH-ACC', '2026-09-22', 'P001', 'GH-ACC', 109, 12.00);

INSERT INTO staging.clean_feedback
    (run_id, source_record_id, feedback_id, feedback_date, customer_id, product_code, rating, channel, comment)
VALUES
    ('11111111-1111-1111-1111-111111111111', 'F000103', 'F000103', '2026-11-19', 4770, 'P002', 4, 'in_store', 'Would recommend'),
    ('11111111-1111-1111-1111-111111111111', 'F000128', 'F000128', '2026-12-06', 3060, 'P002', 5, 'in_store', 'Excellent service'),
    ('11111111-1111-1111-1111-111111111111', 'F000189', 'F000189', '2026-11-07', 7224, 'P003', 3, 'online', NULL);
