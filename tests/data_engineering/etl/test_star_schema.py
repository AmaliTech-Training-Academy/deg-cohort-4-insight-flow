"""Card #41 - ETL tests: the star schema warehouse (US-06).

Source: David's migrations (data-engineering/warehouse/alembic/versions 001-004) and his
answers to QA (16 Dec). These run on an empty warehouse after `alembic upgrade head`:
the fact tables have no rows until the pipeline runs, so every test that needs fact rows
inserts its own inside a transaction that is rolled back.
"""
import uuid
from datetime import date

import pytest
from sqlalchemy import inspect, text
from sqlalchemy.exc import IntegrityError

pytestmark = pytest.mark.etl

DIMENSIONS = {"dim_date", "dim_product", "dim_region", "dim_customer", "dim_channel"}
FACTS = {"fact_sales", "fact_feedback", "fact_inventory"}

# Which dimensions each fact table must link to (David: feedback has no region,
# inventory has no customer, by design).
FACT_LINKS = {
    "fact_sales": {"dim_date", "dim_product", "dim_region", "dim_customer", "dim_channel"},
    "fact_feedback": {"dim_date", "dim_product", "dim_customer", "dim_channel"},
    "fact_inventory": {"dim_date", "dim_product", "dim_region"},
}


def links(insp, table):
    return {fk["referred_table"] for fk in insp.get_foreign_keys(table)}


# ---------- structure (ETL-02, ETL-03) ----------

def test_etl02a_all_warehouse_tables_exist(engine):
    tables = set(inspect(engine).get_table_names())
    expected = DIMENSIONS | FACTS | {"etl_run_log", "alembic_version"}
    assert expected <= tables, f"missing: {expected - tables}"
    assert len(tables) == 10, f"David: 10 tables after upgrade head, found {sorted(tables)}"


def test_etl02b_fact_sales_has_the_measures_from_us06(engine):
    cols = {c["name"]: c for c in inspect(engine).get_columns("fact_sales")}
    for name in ("quantity", "unit_price", "total_amount"):
        assert name in cols, f"fact_sales has no {name}"
        assert cols[name]["nullable"] is False, f"fact_sales.{name} must be required"


def test_etl02c_fact_sales_links_to_all_its_dimensions(engine):
    assert links(inspect(engine), "fact_sales") == FACT_LINKS["fact_sales"]


@pytest.mark.parametrize("fact", sorted(FACTS))
def test_etl03a_each_fact_links_only_to_its_own_dimensions(engine, fact):
    assert links(inspect(engine), fact) == FACT_LINKS[fact]


def test_etl03b_warehouse_has_12_foreign_keys(engine):
    insp = inspect(engine)
    total = sum(len(insp.get_foreign_keys(t)) for t in FACTS)
    assert total == 12


@pytest.mark.parametrize("fact", sorted(FACTS))
def test_etl03c_every_fact_row_carries_its_lineage(engine, fact):
    # Prepares US-14 (trace each data point): source, record id and run on every row.
    cols = {c["name"] for c in inspect(engine).get_columns(fact)}
    assert {"source_name", "source_record_id", "run_id", "loaded_at"} <= cols


def test_etl03d_warehouse_has_13_check_constraints(engine):
    insp = inspect(engine)
    tables = DIMENSIONS | FACTS | {"etl_run_log"}
    total = sum(len(insp.get_check_constraints(t)) for t in tables)
    assert total == 13


# ---------- seeded dimensions ----------

def test_seed01_five_products_and_service_pro_not_stocked(tx):
    rows = dict(tx.execute(text("SELECT product_name, is_stocked FROM dim_product")).all())
    assert set(rows) == {"Widget A", "Widget B", "Gadget X", "Gadget Y", "Service Pro"}
    assert rows["Service Pro"] is False
    assert sum(rows.values()) == 4


def test_seed02_four_regions_in_ghana_and_rwanda(tx):
    rows = tx.execute(text("SELECT region_name, country FROM dim_region")).all()
    assert {r.region_name for r in rows} == {"Ghana-Accra", "Ghana-Kumasi", "Rwanda-Kigali", "Rwanda-Huye"}
    assert sorted(r.country for r in rows) == ["Ghana", "Ghana", "Rwanda", "Rwanda"]


def test_seed03_two_channels(tx):
    codes = {r[0] for r in tx.execute(text("SELECT channel_code FROM dim_channel"))}
    assert codes == {"in_store", "online"}


def test_seed04_dim_date_covers_2025_to_2027_with_no_gaps(tx):
    first, last, n = tx.execute(
        text("SELECT MIN(full_date), MAX(full_date), COUNT(*) FROM dim_date")).one()
    assert (first, last) == (date(2025, 1, 1), date(2027, 12, 31))
    assert n == (last - first).days + 1, "one row per day, no gaps"


def test_seed05_dim_date_attributes_are_correct(tx):
    # 2026-12-19 is a Saturday in Q4
    row = tx.execute(text("SELECT * FROM dim_date WHERE date_key = 20261219")).mappings().one()
    assert row["full_date"] == date(2026, 12, 19)
    assert (row["month"], row["quarter"], row["year"]) == (12, 4, 2026)
    assert (row["day_of_week"], row["day_name"], row["is_weekend"]) == (6, "Saturday", True)


# ---------- rules enforced by the database (ETL-03, ETL-04, ETL-05) ----------

@pytest.fixture
def keys(tx):
    """Valid dimension keys, plus a test customer that is rolled back afterwards."""
    k = {
        "date_key": 20261102,
        "product_key": tx.execute(text("SELECT MIN(product_key) FROM dim_product")).scalar(),
        "region_key": tx.execute(text("SELECT MIN(region_key) FROM dim_region")).scalar(),
        "channel_key": tx.execute(text("SELECT MIN(channel_key) FROM dim_channel")).scalar(),
    }
    k["customer_key"] = tx.execute(text(
        "INSERT INTO dim_customer (customer_id) VALUES (9998) "
        "ON CONFLICT (customer_id) DO UPDATE SET customer_id = EXCLUDED.customer_id "
        "RETURNING customer_key")).scalar()
    return k


def insert_sale(tx, keys, record_id="QA-1", quantity=2, unit_price="40.00", total="80.00", **override):
    values = {**keys, "quantity": quantity, "unit_price": unit_price, "total_amount": total,
              "source_name": "qa_test", "source_record_id": record_id, "run_id": uuid.uuid4(),
              **override}
    tx.execute(text("""
        INSERT INTO fact_sales (date_key, product_key, region_key, customer_key, channel_key,
                                quantity, unit_price, total_amount, source_name, source_record_id, run_id)
        VALUES (:date_key, :product_key, :region_key, :customer_key, :channel_key,
                :quantity, :unit_price, :total_amount, :source_name, :source_record_id, :run_id)
    """), values)


def expect_refused(tx, action):
    """The database must refuse the insert. A savepoint keeps the test transaction usable."""
    sp = tx.begin_nested()
    with pytest.raises(IntegrityError):
        action()
    sp.rollback()


def test_etl04a_valid_sale_is_accepted(tx, keys):
    insert_sale(tx, keys)
    assert tx.execute(text("SELECT COUNT(*) FROM fact_sales WHERE source_name = 'qa_test'")).scalar() == 1


def test_etl04b_total_not_equal_quantity_times_price_is_refused(tx, keys):
    expect_refused(tx, lambda: insert_sale(tx, keys, total="81.00"))


@pytest.mark.parametrize("field,value", [("quantity", 0), ("quantity", -1), ("unit_price", "-1.00")])
def test_etl04c_zero_or_negative_values_are_refused(tx, keys, field, value):
    bad = {"quantity": 2, "unit_price": "40.00"}
    bad[field] = value
    total = float(bad["quantity"]) * float(bad["unit_price"])
    expect_refused(tx, lambda: insert_sale(tx, keys, total=f"{total:.2f}", **bad))


def test_etl03e_sale_pointing_to_unknown_product_is_refused(tx, keys):
    expect_refused(tx, lambda: insert_sale(tx, keys, product_key=999999))


def test_etl05a_same_source_record_twice_is_refused(tx, keys):
    insert_sale(tx, keys, record_id="QA-DUP")
    expect_refused(tx, lambda: insert_sale(tx, keys, record_id="QA-DUP"))


def test_etl05b_same_inventory_snapshot_twice_is_refused(tx, keys):
    sql = text("""
        INSERT INTO fact_inventory (date_key, product_key, region_key, stock_on_hand, unit_cost,
                                    stock_value, source_name, source_record_id, run_id)
        VALUES (:d, :p, :r, 10, 5.00, 50.00, 'qa_test', :rec, :run)
    """)
    args = {"d": keys["date_key"], "p": keys["product_key"], "r": keys["region_key"]}
    tx.execute(sql, {**args, "rec": "QA-INV-1", "run": uuid.uuid4()})
    expect_refused(tx, lambda: tx.execute(sql, {**args, "rec": "QA-INV-2", "run": uuid.uuid4()}))


@pytest.mark.parametrize("rating", [0, 6])
def test_etl04d_feedback_rating_outside_1_to_5_is_refused(tx, keys, rating):
    sql = text("""
        INSERT INTO fact_feedback (date_key, product_key, customer_key, channel_key, rating,
                                   source_name, source_record_id, run_id)
        VALUES (:d, :p, :c, :ch, :rating, 'qa_test', 'QA-FB-1', :run)
    """)
    expect_refused(tx, lambda: tx.execute(sql, {
        "d": keys["date_key"], "p": keys["product_key"], "c": keys["customer_key"],
        "ch": keys["channel_key"], "rating": rating, "run": uuid.uuid4()}))


# ---------- after the pipeline has run ----------

def test_etl06_loaded_warehouse_matches_the_manifest(tx, manifest):
    """After a full load of Prince's sample data (see tests/e2e), the warehouse totals match
    his manifest. Rows from QA tests (source_record_id 'QA-...') are left out."""
    prince = "source_record_id NOT LIKE 'QA-%'"
    sales = tx.execute(text(f"SELECT COUNT(*) FROM fact_sales WHERE {prince}")).scalar()
    if sales == 0:
        pytest.skip("No sample data in the warehouse yet: run the full load (tests/e2e) first")
    t = manifest["totals"]
    revenue, units = tx.execute(text(
        f"SELECT SUM(total_amount), SUM(quantity) FROM fact_sales WHERE {prince}")).one()
    assert sales == t["expected_loaded_sales"]
    assert float(revenue) == pytest.approx(t["expected_revenue"], abs=0.005)
    assert units == t["expected_units"]
    assert tx.execute(text(f"SELECT COUNT(*) FROM fact_feedback WHERE {prince}")).scalar() \
        == t["expected_loaded_feedback"]
    assert tx.execute(text(f"SELECT COUNT(*) FROM fact_inventory WHERE {prince}")).scalar() \
        == t["expected_loaded_inventory"]
