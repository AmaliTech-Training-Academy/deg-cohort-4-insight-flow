-- Test fixture: the staging tables validate_run reads and writes that clean_staging.sql
-- (tests/etl/fixtures) does not create: the 4 raw_* tables and rejected_records.
-- Generated from Aline's backend models (backend/app/models), so they match the real schema.
-- Run AFTER tests/etl/fixtures/clean_staging.sql (it creates the staging schema).

CREATE TABLE staging.raw_pos_sales (
    id BIGSERIAL PRIMARY KEY,
    run_id UUID NOT NULL REFERENCES staging.pipeline_runs (run_id),
    source_name TEXT NOT NULL,
    source_record_id TEXT,
    ingested_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    sale_id TEXT, sale_date TEXT, product_code TEXT, region_code TEXT,
    customer_id TEXT, quantity TEXT, unit_price TEXT
);
CREATE INDEX ix_staging_raw_pos_sales_run_id ON staging.raw_pos_sales (run_id);

CREATE TABLE staging.raw_online_orders (
    id BIGSERIAL PRIMARY KEY,
    run_id UUID NOT NULL REFERENCES staging.pipeline_runs (run_id),
    source_name TEXT NOT NULL,
    source_record_id TEXT,
    ingested_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    order_id TEXT, order_date TEXT, product_code TEXT, region_code TEXT,
    customer_id TEXT, quantity TEXT, unit_price TEXT, order_status TEXT
);
CREATE INDEX ix_staging_raw_online_orders_run_id ON staging.raw_online_orders (run_id);

CREATE TABLE staging.raw_inventory (
    id BIGSERIAL PRIMARY KEY,
    run_id UUID NOT NULL REFERENCES staging.pipeline_runs (run_id),
    source_name TEXT NOT NULL,
    source_record_id TEXT,
    ingested_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    snapshot_date TEXT, product_code TEXT, region_code TEXT, stock_on_hand TEXT, unit_cost TEXT
);
CREATE INDEX ix_staging_raw_inventory_run_id ON staging.raw_inventory (run_id);

CREATE TABLE staging.raw_feedback (
    id BIGSERIAL PRIMARY KEY,
    run_id UUID NOT NULL REFERENCES staging.pipeline_runs (run_id),
    source_name TEXT NOT NULL,
    source_record_id TEXT,
    ingested_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    feedback_id TEXT, feedback_date TEXT, customer_id TEXT, product_code TEXT,
    rating TEXT, channel TEXT, comment TEXT
);
CREATE INDEX ix_staging_raw_feedback_run_id ON staging.raw_feedback (run_id);

CREATE TABLE staging.rejected_records (
    id BIGSERIAL PRIMARY KEY,
    run_id UUID NOT NULL REFERENCES staging.pipeline_runs (run_id),
    source_name TEXT NOT NULL,
    source_record_id TEXT,
    rule TEXT NOT NULL,
    reason TEXT NOT NULL,
    raw_payload JSONB NOT NULL,
    rejected_at TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE INDEX ix_staging_rejected_records_run_id ON staging.rejected_records (run_id);