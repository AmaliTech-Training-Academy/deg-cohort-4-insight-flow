"""Fixtures for the metric tests: Olivier's module, a hand-made dataset, and Prince's
sample data cleaned independently by QA."""
import importlib
import sys
from pathlib import Path

import pandas as pd
import pytest

REPO = Path(__file__).parents[3]
DATA_ENGINEERING = REPO / "data-engineering"
GENERATOR = REPO / "data-generator"


@pytest.fixture(scope="session")
def bm():
    """Olivier's business_metrics module (skips until it is in this checkout)."""
    if not (DATA_ENGINEERING / "business_metrics.py").exists():
        pytest.skip("data-engineering/business_metrics.py not here yet "
                    "(Olivier's branch feature/analytics-reporting not merged)")
    sys.path.insert(0, str(DATA_ENGINEERING))
    return importlib.import_module("business_metrics")


# ---------- small hand-made dataset: every expected value is worked out by hand ----------

@pytest.fixture
def sales():
    rows = [
        # date,        product,      region,          qty, price
        ("2026-11-01", "Widget A",   "Rwanda-Kigali",   2, 24.50),   # 49.00
        ("2026-11-01", "Gadget X",   "Ghana-Accra",     1, 49.90),   # 49.90
        # 2026-11-02: no sales
        ("2026-11-03", "Widget B",   "Rwanda-Huye",     4, 35.00),   # 140.00
        ("2026-11-03", "Gadget Y",   "Ghana-Kumasi",    2, 49.00),   # 98.00
        ("2026-11-04", "Service Pro", "Ghana-Accra",    1, 120.00),  # 120.00
        ("2026-11-04", "Widget A",   "Rwanda-Kigali",   1, 24.50),   # 24.50
        ("2026-11-04", "Gadget Y",   "Rwanda-Kigali",   0, 49.00),   # excluded: quantity 0
        ("2026-11-04", "Gadget Y",   "Rwanda-Kigali",  -3, 49.00),   # excluded: negative
        ("2026-11-04", "Gadget Y",   "Rwanda-Kigali", "x", 49.00),   # excluded: not a number
    ]
    return pd.DataFrame(rows, columns=["date", "product", "region", "quantity", "unit_price"])


@pytest.fixture
def feedback():
    rows = [
        ("2026-11-01", "Widget A", 5), ("2026-11-01", "Widget A", 4),
        ("2026-11-02", "Widget A", 2), ("2026-11-03", "Gadget X", 3),
        ("2026-11-03", "Gadget X", 4), ("2026-11-04", "Gadget X", 1),
        ("2026-11-04", "Gadget X", 0),   # excluded: below 1
        ("2026-11-04", "Gadget X", 6),   # excluded: above 5
    ]
    return pd.DataFrame(rows, columns=["date", "product", "rating"])


@pytest.fixture
def inventory():
    rows = [
        # date,        product,    region,          stock
        ("2026-11-01", "Widget A", "Rwanda-Kigali", 10),
        ("2026-11-01", "Widget A", "Ghana-Accra",   10),   # 20 in total on 11-01
        ("2026-11-04", "Widget A", "Rwanda-Kigali",  5),
        ("2026-11-04", "Widget A", "Ghana-Accra",    5),   # 10 in total on 11-04
        ("2026-11-01", "Widget B", "Rwanda-Huye",    8),
        ("2026-11-04", "Widget B", "Rwanda-Huye",    0),
    ]
    return pd.DataFrame(rows, columns=["date", "product", "region", "stock_quantity"])


# ---------- Prince's sample data, cleaned independently by QA ----------

def _parse_date(value):
    """ISO dates, and the non-ISO dd/mm/yyyy that Prince's rules fix. Anything else: NaT."""
    for fmt in ("%Y-%m-%d", "%d/%m/%Y"):
        d = pd.to_datetime(str(value).strip(), format=fmt, errors="coerce")
        if not pd.isna(d):
            return d
    return pd.NaT


def _clean_codes(series):
    return series.astype("string").str.strip().str.upper()


@pytest.fixture(scope="session")
def prince_sales():
    """pos_sales.csv after QA's own cleaning: fix codes and dates, drop invalid rows and duplicates.
    Returned with the column names Olivier's functions expect."""
    path = GENERATOR / "files" / "pos_sales.csv"
    if not path.exists():
        pytest.skip("data-generator/files/pos_sales.csv not found")
    raw = pd.read_csv(path, dtype=str, keep_default_na=False)
    products = pd.read_csv(GENERATOR / "reference" / "products.csv")
    regions = pd.read_csv(GENERATOR / "reference" / "regions.csv")

    df = raw.drop_duplicates().copy()
    df["product_code"] = _clean_codes(df["product_code"])
    df["region_code"] = _clean_codes(df["region_code"])
    df["date"] = df["sale_date"].map(_parse_date)
    df["quantity"] = pd.to_numeric(df["quantity"], errors="coerce")
    df["unit_price"] = pd.to_numeric(df["unit_price"], errors="coerce")
    df = df[
        df["date"].notna()
        & df["quantity"].notna() & (df["quantity"] > 0)
        & df["unit_price"].notna() & (df["unit_price"] >= 0)
        & (df["customer_id"].str.strip() != "")
        & df["product_code"].isin(products["product_code"])
        & df["region_code"].isin(regions["region_code"])
    ]
    df = (df.merge(products[["product_code", "product_name"]], on="product_code")
            .merge(regions[["region_code", "region_name"]], on="region_code"))
    return (df.rename(columns={"product_name": "product", "region_name": "region"})
              [["date", "product", "region", "quantity", "unit_price"]]
              .reset_index(drop=True))


@pytest.fixture(scope="session")
def prince_feedback():
    """feedback.csv after QA's own cleaning (valid date, customer, rating 1-5, no duplicates)."""
    path = GENERATOR / "files" / "feedback.csv"
    if not path.exists():
        pytest.skip("data-generator/files/feedback.csv not found")
    raw = pd.read_csv(path, dtype=str, keep_default_na=False)
    products = pd.read_csv(GENERATOR / "reference" / "products.csv")

    df = raw.drop_duplicates().copy()
    df["product_code"] = _clean_codes(df["product_code"])
    df["date"] = df["feedback_date"].map(_parse_date)
    df["rating"] = pd.to_numeric(df["rating"], errors="coerce")
    df = df[
        df["date"].notna()
        & df["rating"].between(1, 5)
        & (df["customer_id"].str.strip() != "")
        & df["product_code"].isin(products["product_code"])
    ]
    df = df.merge(products[["product_code", "product_name"]], on="product_code")
    return (df.rename(columns={"product_name": "product"})[["date", "product", "rating"]]
              .reset_index(drop=True))
