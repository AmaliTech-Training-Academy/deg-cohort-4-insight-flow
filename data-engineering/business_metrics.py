"""
InsightFlow - Business Metrics (Data Engineer B: Analytics & Reporting)

Issues: #29 Business Metrics, #30 Visualizations (chart data), #31 Regional Analysis

Every metric function:
  * takes plain pandas DataFrames (so it works on the sample CSVs today and on
    the warehouse tomorrow - see the loaders at the bottom),
  * accepts the same optional filters: start_date, end_date, region, country,
  * returns a JSON-ready dict in ONE shared shape:

        {
          "metric":  "<name>",
          "filters": {...the filters that were applied...},
          "labels":  [...x-axis labels for Chart.js...],
          "values":  [...y values, same length as labels...],
          "rows":    [...one dict per label with all the detail...],
          "summary": {...headline numbers for the metric cards...}
        }

  So an API endpoint only has to call the function and return the dict.

Formulas are documented in METRICS.md - keep the two in sync.
"""
from __future__ import annotations

from typing import Optional

import pandas as pd

# Columns each input DataFrame must have (same names from CSV or warehouse).
SALES_COLUMNS = ["date", "product", "region", "quantity", "unit_price"]
FEEDBACK_COLUMNS = ["date", "product", "rating"]          # "region" optional
INVENTORY_COLUMNS = ["date", "product", "region", "stock_quantity"]

TOP_PRODUCTS_BY = ("revenue", "units")
COMPARISON_LEVELS = ("region", "country")


# --------------------------------------------------------------------------
# Helpers
# --------------------------------------------------------------------------
def _check_columns(df: pd.DataFrame, required: list[str], name: str) -> None:
    missing = [c for c in required if c not in df.columns]
    if missing:
        raise ValueError(f"{name} is missing columns: {missing}")


def _to_date(value) -> Optional[pd.Timestamp]:
    return None if value is None else pd.Timestamp(value).normalize()


def _filter(df, start_date=None, end_date=None, region=None, product=None, country=None):
    """Apply the shared filters. Dates are inclusive on both ends."""
    start, end = _to_date(start_date), _to_date(end_date)
    mask = pd.Series(True, index=df.index)
    if start is not None:
        mask &= df["date"] >= start
    if end is not None:
        mask &= df["date"] <= end
    if region is not None and "region" in df.columns:
        mask &= df["region"] == region
    if country is not None and "country" in df.columns:
        mask &= df["country"] == country
    if product is not None:
        mask &= df["product"] == product
    return df[mask]


def _filters_dict(start_date=None, end_date=None, region=None, country=None, **extra):
    out = {
        "start_date": None if start_date is None else str(_to_date(start_date).date()),
        "end_date": None if end_date is None else str(_to_date(end_date).date()),
        "region": region,
        "country": country,
    }
    out.update(extra)
    return out


def _money(x) -> float:
    return round(float(x), 2)


def _shares_percent(amounts, decimals=1) -> list:
    """Percent shares rounded so they ALWAYS add up to exactly 100.

    Plain rounding can give 99.9 or 100.1; this uses the largest-remainder
    method: round everything down, then give the leftover 0.1s to the
    amounts that lost the most in rounding.
    """
    total = float(sum(amounts))
    if total == 0:
        return [0.0 for _ in amounts]
    scale = 10 ** decimals
    exact = [100 * scale * float(a) / total for a in amounts]
    floored = [int(e) for e in exact]
    leftover = 100 * scale - sum(floored)
    for i in sorted(range(len(exact)), key=lambda i: exact[i] - floored[i], reverse=True)[:leftover]:
        floored[i] += 1
    return [f / scale for f in floored]


def _add_country(df: pd.DataFrame) -> pd.DataFrame:
    """Warehouse rows carry dim_region.country. CSV rows don't, so derive it
    from the region name: "Ghana-Accra" -> "Ghana"."""
    derived = df["region"].astype(str).str.split("-").str[0]
    df["country"] = df["country"].fillna(derived) if "country" in df.columns else derived
    return df


def prepare_sales(sales: pd.DataFrame) -> pd.DataFrame:
    """Normalise sales rows. Revenue is ALWAYS quantity x unit_price."""
    _check_columns(sales, SALES_COLUMNS, "sales")
    df = sales.copy()
    df["date"] = pd.to_datetime(df["date"]).dt.normalize()
    df["quantity"] = pd.to_numeric(df["quantity"], errors="coerce")
    df["unit_price"] = pd.to_numeric(df["unit_price"], errors="coerce")
    # Rows the cleansing step should already have removed; drop defensively.
    df = df.dropna(subset=["quantity", "unit_price"])
    df = df[df["quantity"] > 0]
    df["revenue"] = df["quantity"] * df["unit_price"]
    return _add_country(df)


def prepare_feedback(feedback: pd.DataFrame) -> pd.DataFrame:
    """Keep only valid ratings (whole numbers 1-5)."""
    _check_columns(feedback, FEEDBACK_COLUMNS, "feedback")
    df = feedback.copy()
    df["date"] = pd.to_datetime(df["date"]).dt.normalize()
    df["rating"] = pd.to_numeric(df["rating"], errors="coerce")
    return df[df["rating"].between(1, 5)]


def prepare_inventory(inventory: pd.DataFrame) -> pd.DataFrame:
    _check_columns(inventory, INVENTORY_COLUMNS, "inventory")
    df = inventory.copy()
    df["date"] = pd.to_datetime(df["date"]).dt.normalize()
    df["stock_quantity"] = pd.to_numeric(df["stock_quantity"], errors="coerce")
    return _add_country(df.dropna(subset=["stock_quantity"]))


# --------------------------------------------------------------------------
# 1. Daily revenue
# --------------------------------------------------------------------------
def daily_revenue(sales, start_date=None, end_date=None, region=None, country=None) -> dict:
    """Revenue per calendar day = SUM(quantity x unit_price).

    Days inside the range with no sales are included with 0, so the line
    chart has no gaps.
    """
    df = _filter(prepare_sales(sales), start_date, end_date, region, country=country)
    per_day = df.groupby("date")["revenue"].sum()

    start = _to_date(start_date) or (per_day.index.min() if len(per_day) else None)
    end = _to_date(end_date) or (per_day.index.max() if len(per_day) else None)
    if start is not None and end is not None:
        per_day = per_day.reindex(pd.date_range(start, end, freq="D"), fill_value=0)

    labels = [d.strftime("%Y-%m-%d") for d in per_day.index]
    values = [_money(v) for v in per_day.values]
    total = sum(values)
    return {
        "metric": "daily_revenue",
        "filters": _filters_dict(start_date, end_date, region, country),
        "labels": labels,
        "values": values,
        "rows": [{"date": d, "revenue": v} for d, v in zip(labels, values)],
        "summary": {
            "total_revenue": _money(total),
            "average_daily_revenue": _money(total / len(values)) if values else 0.0,
            "days": len(values),
        },
    }


# --------------------------------------------------------------------------
# 2. Top products
# --------------------------------------------------------------------------
def top_products(sales, limit=5, by="revenue", start_date=None, end_date=None,
                 region=None, country=None) -> dict:
    """Rank products by total revenue (default) or by units sold.

    Ties: the other measure breaks the tie, then product name A-Z.
    """
    if by not in TOP_PRODUCTS_BY:
        raise ValueError(f"by must be one of {TOP_PRODUCTS_BY}")
    df = _filter(prepare_sales(sales), start_date, end_date, region, country=country)
    grouped = (df.groupby("product")
                 .agg(revenue=("revenue", "sum"), units_sold=("quantity", "sum"))
                 .reset_index())
    main, other = ("revenue", "units_sold") if by == "revenue" else ("units_sold", "revenue")
    ranked = (grouped.sort_values([main, other, "product"], ascending=[False, False, True])
                     .head(limit))

    rows = [
        {"rank": i + 1, "product": r["product"], "revenue": _money(r["revenue"]),
         "units_sold": int(r["units_sold"])}
        for i, (_, r) in enumerate(ranked.iterrows())
    ]
    key = "revenue" if by == "revenue" else "units_sold"
    return {
        "metric": "top_products",
        "filters": _filters_dict(start_date, end_date, region, country, limit=limit, by=by),
        "labels": [r["product"] for r in rows],
        "values": [r[key] for r in rows],
        "rows": rows,
        "summary": {"products_ranked": len(rows), "ranked_by": by},
    }


# --------------------------------------------------------------------------
# 3. Customer satisfaction
# --------------------------------------------------------------------------
def customer_satisfaction(feedback, start_date=None, end_date=None, region=None,
                          product=None, country=None) -> dict:
    """Two numbers, both from valid ratings (1-5) only:

    * average_rating = mean(rating)
    * csat_percent   = ratings of 4 or 5 / all ratings x 100

    Chart: average rating per product.
    """
    if "region" not in feedback.columns:
        # feedback has no region (warehouse) -> region/country filters cannot apply; say so in "filters"
        region = country = None
    elif country is not None:
        feedback = _add_country(feedback.copy())
    df = _filter(prepare_feedback(feedback), start_date, end_date, region, product, country)
    n = len(df)
    per_product = (df.groupby("product")
                     .agg(average_rating=("rating", "mean"),
                          responses=("rating", "size"),
                          satisfied=("rating", lambda r: (r >= 4).sum()))
                     .reset_index()
                     .sort_values("product"))

    rows = [
        {"product": r["product"],
         "average_rating": round(float(r["average_rating"]), 2),
         "csat_percent": round(float(100 * r["satisfied"] / r["responses"]), 1),
         "responses": int(r["responses"])}
        for _, r in per_product.iterrows()
    ]
    return {
        "metric": "customer_satisfaction",
        "filters": _filters_dict(start_date, end_date, region, country, product=product),
        "labels": [r["product"] for r in rows],
        "values": [r["average_rating"] for r in rows],
        "rows": rows,
        "summary": {
            "average_rating": round(float(df["rating"].mean()), 2) if n else None,
            "csat_percent": round(float(100 * (df["rating"] >= 4).sum() / n), 1) if n else None,
            "responses": n,
        },
    }


# --------------------------------------------------------------------------
# 4. Inventory turnover
# --------------------------------------------------------------------------
def inventory_turnover(sales, inventory, start_date=None, end_date=None,
                       region=None, country=None) -> dict:
    """Inventory turnover (unit based) for the period:

        turnover = units sold in period / average stock on hand in period

    average stock on hand = mean of the stock snapshots in the period
    (stock is first summed across regions per date when no region filter).
    A product with average stock 0 gets turnover None (not divisible).
    """
    s = _filter(prepare_sales(sales), start_date, end_date, region, country=country)
    inv = _filter(prepare_inventory(inventory), start_date, end_date, region, country=country)
    # Only stocked products count: a product with no inventory snapshots at all
    # (e.g. "Service Pro", is_stocked = false) is left out of turnover entirely.
    s = s[s["product"].isin(prepare_inventory(inventory)["product"].unique())]

    units = s.groupby("product")["quantity"].sum()
    stock_per_day = inv.groupby(["product", "date"])["stock_quantity"].sum()
    avg_stock = stock_per_day.groupby("product").mean()

    rows = []
    for product in sorted(set(units.index) | set(avg_stock.index)):
        u = float(units.get(product, 0))
        a = float(avg_stock.get(product, 0))
        rows.append({
            "product": product,
            "units_sold": int(u),
            "average_stock": round(a, 2),
            "turnover": round(u / a, 2) if a > 0 else None,
        })

    total_units = float(units.sum())
    overall_avg_stock = float(inv.groupby("date")["stock_quantity"].sum().mean()) if len(inv) else 0.0
    return {
        "metric": "inventory_turnover",
        "filters": _filters_dict(start_date, end_date, region, country),
        "labels": [r["product"] for r in rows],
        "values": [r["turnover"] for r in rows],
        "rows": rows,
        "summary": {
            "overall_turnover": round(total_units / overall_avg_stock, 2) if overall_avg_stock > 0 else None,
            "units_sold": int(total_units),
            "average_stock": round(overall_avg_stock, 2),
        },
    }


# --------------------------------------------------------------------------
# 5. Regional comparison
# --------------------------------------------------------------------------
def regional_comparison(sales, feedback=None, inventory=None, start_date=None,
                        end_date=None, level="region") -> dict:
    """Compare regions (level="region") or countries (level="country").

    One row per group:
      revenue_share_percent = group revenue / total revenue x 100 (always sums to 100)
      average_order_value   = group revenue / number of sales rows (orders)
    Satisfaction is added only if the feedback data has a 'region' column;
    turnover only if inventory data is supplied.

    "monthly" holds revenue per calendar month for each group, ready for a
    grouped bar chart: labels = months, one series per group (US-11).
    """
    if level not in COMPARISON_LEVELS:
        raise ValueError(f"level must be one of {COMPARISON_LEVELS}")
    s = _filter(prepare_sales(sales), start_date, end_date)
    grand_total = float(s["revenue"].sum())
    grouped = (s.groupby(level)
                .agg(revenue=("revenue", "sum"), units_sold=("quantity", "sum"),
                     orders=("revenue", "size"))
                .reset_index()
                .sort_values(["revenue", level], ascending=[False, True]))
    country_of = s.drop_duplicates("region").set_index("region")["country"].to_dict()

    fb = None
    if feedback is not None and "region" in feedback.columns:
        fb = _add_country(_filter(prepare_feedback(feedback), start_date, end_date))

    shares = _shares_percent(grouped["revenue"].tolist())
    rows = []
    for share, (_, r) in zip(shares, grouped.iterrows()):
        name = r[level]
        row = {"region": name, "country": country_of.get(name)} if level == "region" else {"country": name}
        row.update({
            "revenue": _money(r["revenue"]),
            "units_sold": int(r["units_sold"]),
            "orders": int(r["orders"]),
            "average_order_value": _money(r["revenue"] / r["orders"]),
            "revenue_share_percent": share,
        })
        if fb is not None:
            sat = customer_satisfaction(fb, **{level: name})["summary"]
            row["average_rating"] = sat["average_rating"]
            row["csat_percent"] = sat["csat_percent"]
        if inventory is not None:
            row["inventory_turnover"] = inventory_turnover(
                sales, inventory, start_date, end_date, **{level: name})["summary"]["overall_turnover"]
        rows.append(row)

    # Monthly revenue per group; months with no sales are 0.
    names = [r[level] for r in rows]
    if len(s):
        s = s.assign(month=s["date"].dt.to_period("M"))
        months = pd.period_range(s["month"].min(), s["month"].max(), freq="M")
        table = (s.pivot_table(index="month", columns=level, values="revenue", aggfunc="sum")
                  .reindex(index=months, columns=names).fillna(0))
        monthly = {
            "labels": [str(m) for m in months],
            "series": [{"name": n, "values": [_money(v) for v in table[n]]} for n in names],
        }
    else:
        monthly = {"labels": [], "series": []}

    best = names[0] if names else None
    plural = "regions" if level == "region" else "countries"
    return {
        "metric": "regional_comparison",
        "filters": _filters_dict(start_date, end_date, None, None, level=level),
        "labels": names,
        "values": [r["revenue"] for r in rows],
        "rows": rows,
        "monthly": monthly,
        "summary": {plural: len(rows), f"top_{level}_by_revenue": best,
                    "total_revenue": _money(grand_total)},
    }


# --------------------------------------------------------------------------
# Loaders - same column names whichever source is used
# --------------------------------------------------------------------------
def load_from_csv(sales_path="sample_sales.csv", feedback_path="sample_feedback.csv",
                  inventory_path=None):
    """Use until the warehouse is loaded."""
    sales = pd.read_csv(sales_path)
    feedback = pd.read_csv(feedback_path) if feedback_path else None
    inventory = pd.read_csv(inventory_path) if inventory_path else None
    return sales, feedback, inventory


# Queries match David's Alembic migrations 001-004 (warehouse/alembic/versions).
# NUMERIC columns are cast to float so pandas gets numbers, not Decimal objects.
WAREHOUSE_SALES_SQL = """
SELECT d.full_date            AS date,
       p.product_name         AS product,
       r.region_name          AS region,
       r.country              AS country,
       c.channel_code         AS channel,
       f.quantity,
       f.unit_price::float    AS unit_price
FROM fact_sales f
JOIN dim_date    d ON f.date_key    = d.date_key
JOIN dim_product p ON f.product_key = p.product_key
JOIN dim_region  r ON f.region_key  = r.region_key
JOIN dim_channel c ON f.channel_key = c.channel_key
"""

# fact_feedback has no region (the source data has none).
WAREHOUSE_FEEDBACK_SQL = """
SELECT d.full_date    AS date,
       p.product_name AS product,
       c.channel_code AS channel,
       f.rating
FROM fact_feedback f
JOIN dim_date    d ON f.date_key    = d.date_key
JOIN dim_product p ON f.product_key = p.product_key
JOIN dim_channel c ON f.channel_key = c.channel_key
"""

# fact_inventory is a periodic snapshot: one row per date x product x region.
WAREHOUSE_INVENTORY_SQL = """
SELECT d.full_date            AS date,
       p.product_name         AS product,
       r.region_name          AS region,
       r.country              AS country,
       f.stock_on_hand        AS stock_quantity,
       f.unit_cost::float     AS unit_cost
FROM fact_inventory f
JOIN dim_date    d ON f.date_key    = d.date_key
JOIN dim_product p ON f.product_key = p.product_key
JOIN dim_region  r ON f.region_key  = r.region_key
"""

DEFAULT_WAREHOUSE_URL = (
    "postgresql+psycopg2://insightflow_wh:insightflow_wh_pass@localhost:5433/insightflow_warehouse"
)


def get_warehouse_engine(url: Optional[str] = None):
    """Same env variable and default as warehouse/alembic/env.py."""
    import os
    from dotenv import load_dotenv
    from sqlalchemy import create_engine

    load_dotenv()
    return create_engine(url or os.getenv("WAREHOUSE_DATABASE_URL", DEFAULT_WAREHOUSE_URL))


def load_from_warehouse(engine=None):
    """Read the star schema into the same DataFrame shapes as the CSVs.

    Returns (sales, feedback, inventory).
    """
    engine = engine or get_warehouse_engine()
    sales = pd.read_sql(WAREHOUSE_SALES_SQL, engine)
    feedback = pd.read_sql(WAREHOUSE_FEEDBACK_SQL, engine)
    inventory = pd.read_sql(WAREHOUSE_INVENTORY_SQL, engine)
    return sales, feedback, inventory


if __name__ == "__main__":
    # python business_metrics.py            -> read the sample CSVs
    # python business_metrics.py warehouse  -> read the warehouse
    import json
    import sys

    if len(sys.argv) > 1 and sys.argv[1] == "warehouse":
        sales, feedback, inventory = load_from_warehouse()
    else:
        sales, feedback, inventory = load_from_csv()

    results = [daily_revenue(sales), top_products(sales),
               customer_satisfaction(feedback),
               regional_comparison(sales, feedback, inventory)]
    if inventory is not None:
        results.append(inventory_turnover(sales, inventory))
    for result in results:
        print(result["metric"], json.dumps(result["summary"]))
