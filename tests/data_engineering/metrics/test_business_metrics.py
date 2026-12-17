"""Card #41 - metric tests (US-08 to US-11).

Source: Olivier's METRICS.md and business_metrics.py (branch feature/analytics-reporting).
Part 1 uses a small hand-made dataset: every expected value is worked out by hand in the comments.
Part 2 uses Prince's full sample data, cleaned independently by QA, and compares each of
Olivier's functions with QA's own pandas calculation on the same rows.
"""
import pandas as pd
import pytest
from sqlalchemy import text

pytestmark = pytest.mark.metrics

# =====================================================================================
# Part 1 - hand-made dataset (see conftest.py)
# Valid sales: 11-01: 49.00 + 49.90 = 98.90 | 11-02: none | 11-03: 140.00 + 98.00 = 238.00
#              11-04: 120.00 + 24.50 = 144.50 | total 481.40 | 3 invalid rows excluded
# =====================================================================================

def test_met01_daily_revenue_per_day(bm, sales):
    r = bm.daily_revenue(sales)
    assert r["labels"] == ["2026-11-01", "2026-11-02", "2026-11-03", "2026-11-04"]
    assert r["values"] == [98.90, 0.0, 238.00, 144.50]


def test_met01b_daily_revenue_covers_all_90_days_when_range_given(bm, sales):
    r = bm.daily_revenue(sales, start_date="2026-09-15", end_date="2026-12-13")
    assert r["summary"]["days"] == 90 and len(r["labels"]) == 90
    assert (r["labels"][0], r["labels"][-1]) == ("2026-09-15", "2026-12-13")


def test_met02_day_without_sales_shows_zero(bm, sales):
    r = bm.daily_revenue(sales)
    assert dict(zip(r["labels"], r["values"]))["2026-11-02"] == 0.0


def test_met03_total_and_average_exclude_invalid_rows(bm, sales):
    s = bm.daily_revenue(sales)["summary"]
    assert s["total_revenue"] == 481.40          # quantity 0, -3 and "x" are excluded
    assert s["average_daily_revenue"] == 120.35  # 481.40 / 4 days, the empty day included


def test_met04_top_products_by_revenue(bm, sales):
    # Widget B 140.00 | Service Pro 120.00 | Gadget Y 98.00 | Widget A 73.50 | Gadget X 49.90
    r = bm.top_products(sales)
    assert r["labels"] == ["Widget B", "Service Pro", "Gadget Y", "Widget A", "Gadget X"]
    assert r["values"] == [140.00, 120.00, 98.00, 73.50, 49.90]
    assert [row["rank"] for row in r["rows"]] == [1, 2, 3, 4, 5]


def test_met04b_top_products_ties_broken_by_other_measure_then_name(bm):
    # All three have revenue 10. Gadget Y has 1 unit, the other two 2 units -> last.
    # Gadget X and Widget A are fully tied -> name A to Z.
    tied = pd.DataFrame([("2026-11-01", "Gadget Y", "Ghana-Accra", 1, 10.0),
                         ("2026-11-01", "Widget A", "Ghana-Accra", 2, 5.0),
                         ("2026-11-01", "Gadget X", "Ghana-Accra", 2, 5.0)],
                        columns=["date", "product", "region", "quantity", "unit_price"])
    assert bm.top_products(tied)["labels"] == ["Gadget X", "Widget A", "Gadget Y"]


def test_met05_top_products_by_units(bm, sales):
    # Widget B 4 | Widget A 3 | Gadget Y 2 | then 1 unit each: Service Pro (120.00) before Gadget X (49.90)
    r = bm.top_products(sales, by="units")
    assert r["labels"] == ["Widget B", "Widget A", "Gadget Y", "Service Pro", "Gadget X"]
    assert r["values"] == [4, 3, 2, 1, 1]


def test_met05b_top_products_limit(bm, sales):
    assert len(bm.top_products(sales, limit=3)["rows"]) == 3


def test_met06_satisfaction_overall(bm, feedback):
    # valid ratings 5,4,2,3,4,1 (0 and 6 excluded): average 19/6 = 3.17, CSAT 3/6 = 50.0 %
    s = bm.customer_satisfaction(feedback)["summary"]
    assert (s["average_rating"], s["csat_percent"], s["responses"]) == (3.17, 50.0, 6)


def test_met06b_satisfaction_per_product(bm, feedback):
    # Gadget X: 3,4,1 -> 2.67, CSAT 33.3 | Widget A: 5,4,2 -> 3.67, CSAT 66.7
    rows = {r["product"]: r for r in bm.customer_satisfaction(feedback)["rows"]}
    assert (rows["Gadget X"]["average_rating"], rows["Gadget X"]["csat_percent"]) == (2.67, 33.3)
    assert (rows["Widget A"]["average_rating"], rows["Widget A"]["csat_percent"]) == (3.67, 66.7)


def test_met07_regional_comparison(bm, sales):
    # Accra 169.90 (2 orders, 2 units) | Huye 140.00 (1, 4) | Kumasi 98.00 (1, 2) | Kigali 73.50 (2, 3)
    r = bm.regional_comparison(sales)
    rows = {row["region"]: row for row in r["rows"]}
    assert r["labels"] == ["Ghana-Accra", "Rwanda-Huye", "Ghana-Kumasi", "Rwanda-Kigali"]
    assert (rows["Ghana-Accra"]["revenue"], rows["Ghana-Accra"]["orders"],
            rows["Ghana-Accra"]["units_sold"], rows["Ghana-Accra"]["average_order_value"]) == (169.90, 2, 2, 84.95)
    assert (rows["Rwanda-Kigali"]["revenue"], rows["Rwanda-Kigali"]["average_order_value"]) == (73.50, 36.75)
    assert r["summary"]["total_revenue"] == 481.40


def test_met07b_revenue_shares_add_up_to_exactly_100(bm, sales):
    # Plain rounding gives 35.3 + 29.1 + 20.4 + 15.3 = 100.1; Olivier's rule must give 100.0
    rows = bm.regional_comparison(sales)["rows"]
    assert round(sum(r["revenue_share_percent"] for r in rows), 1) == 100.0
    for r in rows:
        exact = 100 * r["revenue"] / 481.40
        assert abs(r["revenue_share_percent"] - exact) <= 0.1, r


def test_met08_date_filters_are_inclusive(bm, sales):
    r = bm.daily_revenue(sales, start_date="2026-11-02", end_date="2026-11-03")
    assert r["labels"] == ["2026-11-02", "2026-11-03"]
    assert r["values"] == [0.0, 238.00]


def test_met08b_region_filter(bm, sales):
    # Rwanda-Kigali sells on 11-01 (49.00) and 11-04 (24.50) only
    r = bm.daily_revenue(sales, region="Rwanda-Kigali")
    assert r["values"] == [49.00, 0.0, 0.0, 24.50]
    top = bm.top_products(sales, region="Rwanda-Kigali")
    assert top["labels"] == ["Widget A"]


def test_met08c_satisfaction_ignores_region_filter(bm, feedback):
    # Feedback has no region, so the filter cannot apply and the response says so
    r = bm.customer_satisfaction(feedback, region="Ghana-Accra")
    assert r["filters"]["region"] is None
    assert r["summary"]["responses"] == 6


def test_met09_inventory_turnover(bm, sales, inventory):
    # Widget A: 3 units / average(20, 10) = 0.2 | Widget B: 4 units / average(8, 0) = 1.0
    # Service Pro and the Gadgets have no stock snapshots -> left out
    # Overall: 7 units / average(28, 10) = 0.37
    r = bm.inventory_turnover(sales, inventory)
    rows = {row["product"]: row for row in r["rows"]}
    assert set(rows) == {"Widget A", "Widget B"}
    assert (rows["Widget A"]["turnover"], rows["Widget B"]["turnover"]) == (0.2, 1.0)
    assert r["summary"]["overall_turnover"] == 0.37


# =====================================================================================
# Part 2 - Prince's full sample data, cleaned by QA, compared with QA's own pandas
# =====================================================================================

def test_met00a_qa_cleaned_sales_match_prince_manifest(prince_sales, manifest):
    # Proves QA's cleaning follows Prince's rules before using it as the answer key
    expected = manifest["sources"]["pos_csv"]
    revenue = (prince_sales["quantity"] * prince_sales["unit_price"]).sum()
    assert len(prince_sales) == expected["expected_loaded"]
    assert round(revenue, 2) == expected["expected_revenue"]
    assert prince_sales["quantity"].sum() == expected["expected_units"]


def test_met00b_qa_cleaned_feedback_matches_prince_manifest(prince_feedback, manifest):
    expected = manifest["sources"]["feedback_csv"]
    assert len(prince_feedback) == expected["expected_loaded"]
    assert round(prince_feedback["rating"].mean(), 2) == expected["expected_avg_rating"]


def test_met11_daily_revenue_matches_qa_on_sample_data(bm, prince_sales, manifest):
    start, end = manifest["date_range"]
    r = bm.daily_revenue(prince_sales, start_date=start, end_date=end)
    qa = (prince_sales.assign(rev=prince_sales["quantity"] * prince_sales["unit_price"])
                      .groupby("date")["rev"].sum()
                      .reindex(pd.date_range(start, end), fill_value=0).round(2))
    assert r["summary"]["days"] == 90
    assert r["values"] == pytest.approx(qa.tolist(), abs=0.005)
    assert r["summary"]["total_revenue"] == pytest.approx(manifest["sources"]["pos_csv"]["expected_revenue"], abs=0.01)


@pytest.mark.parametrize("by", ["revenue", "units"])
def test_met12_top_products_match_qa_on_sample_data(bm, prince_sales, by):
    g = (prince_sales.assign(revenue=prince_sales["quantity"] * prince_sales["unit_price"])
                     .groupby("product").agg(revenue=("revenue", "sum"), units=("quantity", "sum"))
                     .reset_index())
    main, other = ("revenue", "units") if by == "revenue" else ("units", "revenue")
    qa = g.sort_values([main, other, "product"], ascending=[False, False, True]).head(5)
    r = bm.top_products(prince_sales, by=by)
    assert r["labels"] == qa["product"].tolist()


def test_met13_satisfaction_matches_qa_on_sample_data(bm, prince_feedback, manifest):
    s = bm.customer_satisfaction(prince_feedback)["summary"]
    assert s["average_rating"] == manifest["sources"]["feedback_csv"]["expected_avg_rating"]
    assert s["csat_percent"] == round(100 * (prince_feedback["rating"] >= 4).mean(), 1)
    assert s["responses"] == len(prince_feedback)


def test_met14_regional_comparison_matches_qa_on_sample_data(bm, prince_sales):
    df = prince_sales.assign(revenue=prince_sales["quantity"] * prince_sales["unit_price"])
    qa = df.groupby("region").agg(revenue=("revenue", "sum"), units=("quantity", "sum"),
                                  orders=("revenue", "size"))
    r = bm.regional_comparison(prince_sales)
    assert set(r["labels"]) == {"Ghana-Accra", "Ghana-Kumasi", "Rwanda-Kigali", "Rwanda-Huye"}
    for row in r["rows"]:
        q = qa.loc[row["region"]]
        assert row["revenue"] == pytest.approx(round(q["revenue"], 2), abs=0.005)
        assert (row["units_sold"], row["orders"]) == (q["units"], q["orders"])
        assert row["average_order_value"] == pytest.approx(round(q["revenue"] / q["orders"], 2), abs=0.005)
    assert round(sum(row["revenue_share_percent"] for row in r["rows"]), 1) == 100.0


# =====================================================================================
# Part 3 - on the loaded warehouse (skips until the pipeline has loaded data)
# =====================================================================================

def test_met03b_warehouse_revenue_equals_sum_of_total_amount(bm, engine):
    with engine.connect() as conn:
        n, total = conn.execute(text("SELECT COUNT(*), SUM(total_amount) FROM fact_sales")).one()
    if n == 0:
        pytest.skip("fact_sales is empty: the pipeline has not loaded data yet")
    sales, _, _ = bm.load_from_warehouse(engine)
    assert bm.daily_revenue(sales)["summary"]["total_revenue"] == pytest.approx(float(total), abs=0.01)
