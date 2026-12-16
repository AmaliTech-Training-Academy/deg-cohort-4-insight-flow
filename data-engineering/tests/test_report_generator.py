"""Tests for report_generator.py."""
import json
import os
import sys

import pandas as pd

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import report_generator as rg  # noqa: E402

SALES = pd.DataFrame([
    ("2026-12-01", "Widget A", "Rwanda-Kigali", 2, 10.00),
    ("2026-12-01", "Widget B", "Rwanda-Huye", 1, 50.00),
    ("2026-12-03", "Widget A", "Rwanda-Kigali", 3, 10.00),
    ("2026-12-03", "Service Pro", "Ghana-Accra", 1, 10.00),
], columns=["date", "product", "region", "quantity", "unit_price"])
FEEDBACK = pd.DataFrame([("2026-12-01", "Widget A", 5), ("2026-12-02", "Widget B", 2)],
                        columns=["date", "product", "rating"])
INVENTORY = pd.DataFrame([("2026-12-01", "Widget A", "Rwanda-Kigali", 10),
                          ("2026-12-03", "Widget A", "Rwanda-Kigali", 0)],
                         columns=["date", "product", "region", "stock_quantity"])


def test_report_files_and_numbers(tmp_path):
    result = rg.generate_report(data=(SALES, FEEDBACK, INVENTORY), output_dir=str(tmp_path), run_id="run-1")

    html = open(result["html_path"], encoding="utf-8").read()
    for section in ("Daily revenue", "Top 5 products", "Customer satisfaction",
                    "Inventory turnover", "Regional comparison"):
        assert section in html
    assert "$110.00" in html                       # total revenue 20 + 50 + 30 + 10
    assert html.count("data:image/png;base64") == 5  # all 5 charts embedded
    assert "run-1" in html

    data = json.load(open(result["json_path"], encoding="utf-8"))
    assert data["summary"]["daily_revenue"]["total_revenue"] == 110.0
    assert data["summary"]["customer_satisfaction"]["csat_percent"] == 50.0
    assert data["summary"]["inventory_turnover"]["overall_turnover"] == 1.0  # 5 units / avg stock 5


def test_report_without_feedback_or_inventory(tmp_path):
    result = rg.generate_report(data=(SALES, None, None), output_dir=str(tmp_path))
    html = open(result["html_path"], encoding="utf-8").read()
    assert "No feedback data available" in html
    assert "No inventory data available" in html
    assert result["summary"]["customer_satisfaction"] is None


def test_report_with_no_sales_in_period(tmp_path):
    result = rg.generate_report(data=(SALES, FEEDBACK, INVENTORY), output_dir=str(tmp_path),
                                start_date="2025-01-01", end_date="2025-01-02")
    html = open(result["html_path"], encoding="utf-8").read()
    assert result["summary"]["daily_revenue"]["total_revenue"] == 0.0
    assert "InsightFlow Business Report" in html   # still renders, no crash
