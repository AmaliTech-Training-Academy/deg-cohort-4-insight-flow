"""sample_loader.py must reproduce Prince's answer keys exactly
(data-generator/expected/manifest.json and injected_issues.csv)."""
import json
import os
import sys

import pandas as pd
import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
import business_metrics as bm  # noqa: E402
from sample_loader import DEFAULT_DIR, load_from_generator  # noqa: E402

pytestmark = pytest.mark.skipif(not os.path.isdir(DEFAULT_DIR), reason="data-generator/ folder not found")


@pytest.fixture(scope="module")
def data():
    return load_from_generator(return_rejected=True)


@pytest.fixture(scope="module")
def manifest():
    with open(os.path.join(DEFAULT_DIR, "expected", "manifest.json"), encoding="utf-8") as fh:
        return json.load(fh)


def test_rejected_rows_match_injected_issues(data):
    rejected = data[3]
    key = pd.read_csv(os.path.join(DEFAULT_DIR, "expected", "injected_issues.csv"), keep_default_na=False)
    key = key[key["expected_action"] == "reject"]
    cols = ["source_name", "source_record_id", "rule"]
    assert set(map(tuple, rejected[cols].values)) == set(map(tuple, key[cols].values))


def test_loaded_totals_match_manifest(data, manifest):
    sales, feedback, inventory, _ = data
    t = manifest["totals"]
    assert len(sales) == t["expected_loaded_sales"]
    assert round(float((sales["quantity"] * sales["unit_price"]).sum()), 2) == t["expected_revenue"]
    assert int(sales["quantity"].sum()) == t["expected_units"]
    assert len(feedback) == t["expected_loaded_feedback"]
    assert len(inventory) == t["expected_loaded_inventory"]
    for source, channel in (("pos_csv", "in_store"), ("orders_api", "online")):
        part = sales[sales["channel"] == channel]
        assert len(part) == manifest["sources"][source]["expected_loaded"]
        assert round(float((part["quantity"] * part["unit_price"]).sum()), 2) == \
            manifest["sources"][source]["expected_revenue"]


def test_metrics_on_shared_dataset(data, manifest):
    sales, feedback, inventory, _ = data
    start, end = manifest["date_range"]
    rev = bm.daily_revenue(sales, start_date=start, end_date=end)
    assert rev["summary"]["days"] == manifest["days"]                         # MET-01: 90 days
    assert rev["summary"]["total_revenue"] == manifest["totals"]["expected_revenue"]  # MET-03
    sat = bm.customer_satisfaction(feedback)
    assert sat["summary"]["average_rating"] == manifest["sources"]["feedback_csv"]["expected_avg_rating"]
    turnover = bm.inventory_turnover(sales, inventory)
    assert "Service Pro" not in turnover["labels"]                            # MET-09
    shares = [r["revenue_share_percent"] for r in bm.regional_comparison(sales)["rows"]]
    assert round(sum(shares), 1) == 100.0                                     # MET-07
