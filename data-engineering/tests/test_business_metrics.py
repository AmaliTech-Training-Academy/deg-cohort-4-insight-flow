"""Unit tests for business_metrics.py - every expected number is worked out by hand."""
import os
import sys

import pandas as pd
import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import business_metrics as bm  # noqa: E402


@pytest.fixture
def sales():
    return pd.DataFrame([
        # date,        product,    region,          qty, price
        ("2026-12-01", "Widget A", "Rwanda-Kigali", 2, 10.00),   # 20
        ("2026-12-01", "Widget B", "Rwanda-Huye",   1, 50.00),   # 50
        ("2026-12-03", "Widget A", "Rwanda-Kigali", 3, 10.00),   # 30
        ("2026-12-03", "Gadget X", "Ghana-Accra",  10,  1.00),   # 10
        ("2026-12-03", "Gadget X", "Ghana-Accra",  -1,  1.00),   # invalid -> ignored
    ], columns=["date", "product", "region", "quantity", "unit_price"])


@pytest.fixture
def feedback():
    return pd.DataFrame([
        ("2026-12-01", "Widget A", 5, "Rwanda-Kigali"),
        ("2026-12-01", "Widget A", 4, "Rwanda-Kigali"),
        ("2026-12-02", "Widget B", 2, "Rwanda-Huye"),
        ("2026-12-02", "Widget B", 3, "Rwanda-Huye"),
        ("2026-12-02", "Widget B", 9, "Rwanda-Huye"),   # invalid -> ignored
    ], columns=["date", "product", "rating", "region"])


@pytest.fixture
def inventory():
    return pd.DataFrame([
        ("2026-12-01", "Widget A", "Rwanda-Kigali", 10),
        ("2026-12-03", "Widget A", "Rwanda-Kigali", 0),
        ("2026-12-01", "Widget B", "Rwanda-Huye",   0),
        ("2026-12-03", "Widget B", "Rwanda-Huye",   0),
    ], columns=["date", "product", "region", "stock_quantity"])


def test_daily_revenue_fills_missing_days(sales):
    r = bm.daily_revenue(sales)
    assert r["labels"] == ["2026-12-01", "2026-12-02", "2026-12-03"]
    assert r["values"] == [70.0, 0.0, 40.0]
    assert r["summary"]["total_revenue"] == 110.0
    assert r["summary"]["average_daily_revenue"] == pytest.approx(36.67)


def test_daily_revenue_region_and_date_filter(sales):
    r = bm.daily_revenue(sales, start_date="2026-12-02", end_date="2026-12-03",
                         region="Rwanda-Kigali")
    assert r["values"] == [0.0, 30.0]


def test_top_products_by_revenue(sales):
    r = bm.top_products(sales, limit=2)
    assert r["labels"] == ["Widget A", "Widget B"]   # 50 vs 50 -> units break tie (5 > 1)
    assert r["values"] == [50.0, 50.0]
    assert r["rows"][0]["rank"] == 1


def test_top_products_by_units(sales):
    r = bm.top_products(sales, by="units")
    assert r["labels"] == ["Gadget X", "Widget A", "Widget B"]
    assert r["values"] == [10, 5, 1]


def test_top_products_rejects_bad_by(sales):
    with pytest.raises(ValueError):
        bm.top_products(sales, by="profit")


def test_customer_satisfaction(feedback):
    r = bm.customer_satisfaction(feedback)
    # valid ratings 5,4,2,3 -> mean 3.5 ; 2 of 4 are >= 4 -> 50%
    assert r["summary"] == {"average_rating": 3.5, "csat_percent": 50.0, "responses": 4}
    assert r["labels"] == ["Widget A", "Widget B"]
    assert r["values"] == [4.5, 2.5]


def test_inventory_turnover(sales, inventory):
    r = bm.inventory_turnover(sales, inventory)
    rows = {row["product"]: row for row in r["rows"]}
    assert rows["Widget A"]["turnover"] == 1.0       # 5 units / avg(10, 0)=5
    assert rows["Widget B"]["turnover"] is None      # avg stock 0
    assert "Gadget X" not in rows                    # never stocked (like Service Pro) -> left out
    # overall: stocked units 5 + 1 = 6 ; daily total stock avg(10, 0) = 5 -> 1.2
    assert r["summary"]["overall_turnover"] == 1.2
    assert r["summary"]["units_sold"] == 6


def test_regional_comparison(sales, feedback):
    r = bm.regional_comparison(sales, feedback)
    rows = {row["region"]: row for row in r["rows"]}
    assert rows["Rwanda-Kigali"]["revenue"] == 50.0
    # 50/110 = 45.45 % ; shares are balanced so the total is exactly 100
    assert rows["Rwanda-Kigali"]["revenue_share_percent"] == pytest.approx(45.45, abs=0.1)
    assert round(sum(row["revenue_share_percent"] for row in r["rows"]), 1) == 100.0
    assert rows["Rwanda-Kigali"]["average_order_value"] == 25.0
    assert rows["Rwanda-Kigali"]["csat_percent"] == 100.0
    assert rows["Ghana-Accra"]["revenue"] == 10.0
    assert sum(row["revenue"] for row in r["rows"]) == r["summary"]["total_revenue"]


def test_revenue_shares_add_up_to_exactly_100():
    # 3 equal regions: plain rounding gives 33.3 x 3 = 99.9
    sales = pd.DataFrame([("2026-12-01", "Widget A", r, 1, 10.0) for r in ("A", "B", "C")],
                         columns=["date", "product", "region", "quantity", "unit_price"])
    shares = [row["revenue_share_percent"] for row in bm.regional_comparison(sales)["rows"]]
    assert round(sum(shares), 1) == 100.0
    assert sorted(shares) == [33.3, 33.3, 33.4]


def test_country_filter(sales):
    # Rwanda = Kigali 20 + Huye 50 (12-01) and Kigali 30 (12-03); Ghana-Accra excluded
    r = bm.daily_revenue(sales, country="Rwanda")
    assert r["values"] == [70.0, 0.0, 30.0]
    assert r["filters"]["country"] == "Rwanda"
    assert bm.top_products(sales, country="Ghana")["labels"] == ["Gadget X"]


def test_country_comes_from_warehouse_column_when_present(sales):
    s = sales.assign(country="Elsewhere")          # warehouse rows carry dim_region.country
    assert bm.daily_revenue(s, country="Rwanda")["summary"]["total_revenue"] == 0.0
    assert bm.daily_revenue(s, country="Elsewhere")["summary"]["total_revenue"] == 110.0


def test_regional_rows_include_country(sales):
    rows = {r["region"]: r for r in bm.regional_comparison(sales)["rows"]}
    assert rows["Rwanda-Kigali"]["country"] == "Rwanda"
    assert rows["Ghana-Accra"]["country"] == "Ghana"


def test_comparison_by_country(sales):
    r = bm.regional_comparison(sales, level="country")
    assert r["labels"] == ["Rwanda", "Ghana"]       # 100 vs 10
    assert r["values"] == [100.0, 10.0]
    assert [x["revenue_share_percent"] for x in r["rows"]] == [90.9, 9.1]
    assert r["summary"]["top_country_by_revenue"] == "Rwanda"
    assert r["filters"]["level"] == "country"


def test_monthly_breakdown_for_grouped_bars():
    sales = pd.DataFrame([
        ("2026-10-05", "Widget A", "Ghana-Accra", 1, 10.0),
        ("2026-12-01", "Widget A", "Ghana-Kumasi", 2, 10.0),
        ("2026-12-02", "Widget A", "Rwanda-Huye", 3, 10.0),
    ], columns=["date", "product", "region", "quantity", "unit_price"])
    m = bm.regional_comparison(sales, level="country")["monthly"]
    assert m["labels"] == ["2026-10", "2026-11", "2026-12"]   # empty November kept as 0
    # Ghana 30 = Rwanda 30 -> tie broken by name A-Z
    assert m["series"] == [{"name": "Ghana", "values": [10.0, 0.0, 20.0]},
                           {"name": "Rwanda", "values": [0.0, 0.0, 30.0]}]


def test_comparison_rejects_bad_level(sales):
    with pytest.raises(ValueError):
        bm.regional_comparison(sales, level="city")


def test_missing_column_is_clear_error():
    with pytest.raises(ValueError, match="missing columns"):
        bm.daily_revenue(pd.DataFrame({"date": ["2026-12-01"]}))
