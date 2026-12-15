"""Generate sample data for InsightFlow retail analytics.

Extends the starter generator (Data Engineer C - Data Quality & Sample Data).

One run builds ONE reproducible dataset (fixed seed + fixed dates) and splits it
across the three sources, so no sale exists in two sources:

    Source 1  POS (CSV)            files/sample_sales.csv              300 in-store sales
    Source 2  Online store (API)   source_db/03-seed-online-orders.sql 150 orders (JSONB),
                                   served to the pipeline by the mock orders API
    Source 3  Internal DB          source_db/02-seed-internal-sales.sql 100 bulk sales

Plus:
    files/sample_feedback.csv      220 customer feedback records
    files/inventory.csv            weekly stock levels (13 weeks x 5 products x 4 regions)
    expected/injected_issues.csv   every deliberately bad record and the expected action
    expected/manifest.json         expected counts and totals per source (reconciliation key)

About 5% of each source is deliberately dirty (bad dates, missing values, duplicates,
messy names...). Even after rejecting those, the dataset keeps 500+ valid sales and
200+ valid feedback records over 90 days, 5 products and 4 regions.

Usage:
    python data-generator/generator/sample_data.py            # default seed 42
    python data-generator/generator/sample_data.py --seed 7   # other, still reproducible data
Only the Python standard library is used: nothing to install.
"""
import argparse
import csv
import json
import random
from collections import defaultdict
from datetime import date, datetime, timedelta
from pathlib import Path

# ---------------------------------------------------------------------------
# Reference data (shared by every source)
# ---------------------------------------------------------------------------
PRODUCTS = {
    # name:        (sku,      category,   list_price, popularity, avg_rating)
    "Widget A":    ("SKU-WA", "Widgets",  25.00,      0.30,       4.2),
    "Widget B":    ("SKU-WB", "Widgets",  40.00,      0.24,       3.8),
    "Gadget X":    ("SKU-GX", "Gadgets",  120.00,     0.16,       4.4),
    "Gadget Y":    ("SKU-GY", "Gadgets",  85.00,      0.18,       3.3),
    "Service Pro": ("SKU-SP", "Services", 199.00,     0.12,       3.9),
}
REGIONS = {
    # name:            weight
    "Ghana-Accra":     0.30,
    "Ghana-Kumasi":    0.20,
    "Rwanda-Kigali":   0.32,
    "Rwanda-Huye":     0.18,
}
END_DATE = date(2026, 12, 13)                 # fixed, so every laptop gets the same data
DAYS = 90
START_DATE = END_DATE - timedelta(days=DAYS - 1)  # 2026-09-15

POS_ROWS, ONLINE_ROWS, DB_ROWS, FEEDBACK_ROWS = 300, 150, 100, 220
BULK_DISCOUNT = 0.90                          # internal bulk orders get 10% off list price

# data-generator/generator/sample_data.py -> parents[1] is data-generator/
BASE_DIR = Path(__file__).resolve().parents[1]
DATA_DIR = BASE_DIR / "files"        # CSV files (POS sales, feedback, inventory)
SQL_DIR = BASE_DIR / "source_db"     # blueprint + seeds for the postgres-source container
EXPECTED_DIR = BASE_DIR / "expected" # answer keys for validation, QA and reconciliation

POS_COLUMNS = ["sale_id", "date", "product", "region", "quantity",
               "unit_price", "customer_id", "total"]
FEEDBACK_COLUMNS = ["feedback_id", "date", "customer_id", "product",
                    "rating", "channel", "comment"]

POSITIVE = ["Great product", "Excellent service", "Would recommend", "Good value for money"]
NEUTRAL = ["Average experience", "Okay overall", ""]
NEGATIVE = ["Needs improvement", "Not satisfied", "Delivery was slow", "Stopped working quickly"]


class Issues:
    """Collects every deliberately bad record so QA and reconciliation have an answer key."""

    def __init__(self):
        self.rows = []

    def add(self, source, record_id, issue, action, detail=""):
        self.rows.append({"source": source, "record_id": record_id, "issue": issue,
                          "expected_action": action, "detail": detail})

    def count(self, source, action):
        return sum(1 for r in self.rows if r["source"] == source and r["expected_action"] == action)


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------
def make_customers(rng, n=300):
    return sorted(rng.sample(range(1000, 10000), n))


def pick_date(rng):
    """Pick a day in the window; sales slowly grow over time and weekends are busier."""
    days = list(range(DAYS))
    weights = []
    for d in days:
        day = START_DATE + timedelta(days=d)
        w = 1 + 0.4 * d / (DAYS - 1)
        if day.weekday() >= 5:
            w *= 1.3
        weights.append(w)
    return START_DATE + timedelta(days=rng.choices(days, weights)[0])


def pick_product(rng):
    names = list(PRODUCTS)
    return rng.choices(names, [PRODUCTS[n][3] for n in names])[0]


def pick_region(rng):
    names = list(REGIONS)
    return rng.choices(names, [REGIONS[n] for n in names])[0]


def make_sales(rng, n, prefix, customers, qty_range, price_factor=1.0, hours=(8, 20)):
    """Clean canonical sales. Each source formats these differently afterwards."""
    sales = []
    for i in range(1, n + 1):
        product = pick_product(rng)
        qty = rng.randint(*qty_range)
        price = round(PRODUCTS[product][2] * price_factor, 2)
        day = pick_date(rng)
        ts = datetime(day.year, day.month, day.day, rng.randint(*hours),
                      rng.randint(0, 59), rng.randint(0, 59))
        sales.append({
            "id": f"{prefix}-{i:04d}",
            "date": day,
            "ts": ts,
            "product": product,
            "region": pick_region(rng),
            "quantity": qty,
            "unit_price": price,
            "customer_id": rng.choice(customers),
            "total": round(qty * price, 2),
        })
    return sales


def take(rng, pool, k):
    """Pick k distinct indexes from pool and remove them, so one record gets one issue."""
    chosen = rng.sample(sorted(pool), k)
    pool.difference_update(chosen)
    return chosen


def sql_literal(value):
    if value is None:
        return "NULL"
    if isinstance(value, (int, float)):
        return str(value)
    return "'" + str(value).replace("'", "''") + "'"


def valid_summary(clean, rejected_ids):
    valid = [s for s in clean if s["id"] not in rejected_ids]
    return valid, {
        "expected_valid_rows": len(valid),
        "expected_revenue": round(sum(s["total"] for s in valid), 2),
        "expected_units": sum(s["quantity"] for s in valid),
    }


# ---------------------------------------------------------------------------
# Source 1: POS sales -> CSV  (keeps the starter's function name and columns)
# ---------------------------------------------------------------------------
def generate_sales_data(rng, customers, issues, rows=POS_ROWS):
    """Generate POS (in-store) sales CSV data, including deliberate data quality issues."""
    source = "pos_csv"
    clean = make_sales(rng, rows, "POS", customers, qty_range=(1, 5))
    out = [{
        "sale_id": s["id"], "date": s["date"].isoformat(), "product": s["product"],
        "region": s["region"], "quantity": s["quantity"], "unit_price": f"{s['unit_price']:.2f}",
        "customer_id": s["customer_id"], "total": f"{s['total']:.2f}",
    } for s in clean]

    pool = set(range(rows))
    rejected = set()
    for i in take(rng, pool, 3):                       # dd/mm/yyyy instead of ISO
        out[i]["date"] = clean[i]["date"].strftime("%d/%m/%Y")
        issues.add(source, out[i]["sale_id"], "non_iso_date_format", "fix", out[i]["date"])
    for i in take(rng, pool, 2):                       # date that can't be parsed
        out[i]["date"] = "not-a-date"
        issues.add(source, out[i]["sale_id"], "unparseable_date", "reject")
        rejected.add(out[i]["sale_id"])
    for i in take(rng, pool, 2):                       # text in a number column
        out[i]["quantity"] = "three"
        issues.add(source, out[i]["sale_id"], "non_numeric_quantity", "reject")
        rejected.add(out[i]["sale_id"])
    for i in take(rng, pool, 2):                       # missing product
        out[i]["product"] = ""
        issues.add(source, out[i]["sale_id"], "missing_product", "reject")
        rejected.add(out[i]["sale_id"])
    for i in take(rng, pool, 3):                       # untidy product name
        out[i]["product"] = f"  {clean[i]['product'].lower()} "
        issues.add(source, out[i]["sale_id"], "untidy_product_name", "fix", repr(out[i]["product"]))
    for i in take(rng, pool, 2):                       # missing total (can be recomputed)
        out[i]["total"] = ""
        issues.add(source, out[i]["sale_id"], "missing_total", "fix", "recompute quantity x unit_price")
    for i in take(rng, pool, 3):                       # exact duplicate row
        out.append(dict(out[i]))
        issues.add(source, out[i]["sale_id"], "exact_duplicate_row", "drop_duplicate")

    rng.shuffle(out)
    path = DATA_DIR / "sample_sales.csv"
    with path.open("w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=POS_COLUMNS)
        writer.writeheader()
        writer.writerows(out)
    print(f"Generated {len(out)} rows -> {path.relative_to(BASE_DIR)}")

    valid, summary = valid_summary(clean, rejected)
    return valid, {"rows_in_source": len(out), **summary}


# ---------------------------------------------------------------------------
# Source 2: Online orders -> JSONB rows in postgres-source (served by the mock API)
# ---------------------------------------------------------------------------
def generate_online_orders(rng, customers, issues, rows=ONLINE_ROWS):
    """Generate online store orders as nested JSON (API feed simulation)."""
    source = "online_api"
    clean = make_sales(rng, rows, "ON", customers, qty_range=(1, 3), hours=(0, 23))
    orders = [{
        "order_id": s["id"],
        "ordered_at": s["ts"].strftime("%Y-%m-%dT%H:%M:%SZ"),
        "status": "completed",
        "customer": {"id": s["customer_id"]},
        "item": {"sku": PRODUCTS[s["product"]][0], "name": s["product"],
                 "qty": s["quantity"], "price": s["unit_price"]},
        "shipping_region": s["region"],
        "order_total": s["total"],
    } for s in clean]

    pool = set(range(rows))
    rejected = set()
    for i in take(rng, pool, 2):                       # missing field
        del orders[i]["shipping_region"]
        issues.add(source, orders[i]["order_id"], "missing_shipping_region", "reject")
        rejected.add(orders[i]["order_id"])
    for i in take(rng, pool, 2):                       # unknown product
        orders[i]["item"]["name"] = "Gizmo Z"
        orders[i]["item"]["sku"] = "SKU-GZ"
        issues.add(source, orders[i]["order_id"], "unknown_product", "reject", "Gizmo Z")
        rejected.add(orders[i]["order_id"])
    for i in take(rng, pool, 1):                       # missing customer
        orders[i]["customer"]["id"] = None
        issues.add(source, orders[i]["order_id"], "missing_customer_id", "reject")
        rejected.add(orders[i]["order_id"])
    for i in take(rng, pool, 2):                       # total does not match qty x price
        orders[i]["order_total"] = round(clean[i]["total"] * 1.5, 2)
        issues.add(source, orders[i]["order_id"], "total_mismatch", "fix",
                   f"sent {orders[i]['order_total']}, correct {clean[i]['total']}")
    for i in take(rng, pool, 2):                       # lowercase region
        orders[i]["shipping_region"] = clean[i]["region"].lower()
        issues.add(source, orders[i]["order_id"], "region_wrong_case", "fix", orders[i]["shipping_region"])
    for i in take(rng, pool, 2):                       # same order sent twice
        orders.append(json.loads(json.dumps(orders[i])))
        issues.add(source, orders[i]["order_id"], "duplicate_order_id", "drop_duplicate")

    orders.sort(key=lambda o: o["ordered_at"])
    path = SQL_DIR / "03-seed-online-orders.sql"
    with path.open("w", encoding="utf-8") as f:
        f.write("-- GENERATED by sample_data.py - do not edit by hand.\n")
        f.write("-- Source 2: online store orders. Read ONLY through the mock orders REST API.\n")
        f.write("INSERT INTO online_store.orders (payload) VALUES\n")
        f.write(",\n".join(f"({sql_literal(json.dumps(o))}::jsonb)" for o in orders))
        f.write(";\n")
    print(f"Generated {len(orders)} orders -> {path.relative_to(BASE_DIR)}")

    valid, summary = valid_summary(clean, rejected)
    return valid, {"rows_in_source": len(orders), **summary}


# ---------------------------------------------------------------------------
# Source 3: Internal bulk sales -> internal_sales table in postgres-source
# ---------------------------------------------------------------------------
def generate_internal_db_sales(rng, customers, issues, rows=DB_ROWS):
    """Generate internal (bulk/corporate) sales as SQL INSERTs for the database source."""
    source = "internal_db"
    clean = make_sales(rng, rows, "DB", customers, qty_range=(10, 50), price_factor=BULK_DISCOUNT)
    out = [{
        "sale_ref": s["id"], "sale_date": s["date"].isoformat(), "product_name": s["product"],
        "region": s["region"], "quantity": s["quantity"], "unit_price": s["unit_price"],
        "customer_id": s["customer_id"],
    } for s in clean]

    pool = set(range(rows))
    rejected = set()
    for i in take(rng, pool, 1):
        out[i]["product_name"] = None
        issues.add(source, out[i]["sale_ref"], "null_product_name", "reject")
        rejected.add(out[i]["sale_ref"])
    for i in take(rng, pool, 1):
        out[i]["region"] = None
        issues.add(source, out[i]["sale_ref"], "null_region", "reject")
        rejected.add(out[i]["sale_ref"])
    for i in take(rng, pool, 2):
        out[i]["quantity"] = -clean[i]["quantity"]
        issues.add(source, out[i]["sale_ref"], "negative_quantity", "reject", str(out[i]["quantity"]))
        rejected.add(out[i]["sale_ref"])
    for i in take(rng, pool, 1):
        out[i]["sale_date"] = (END_DATE + timedelta(days=rng.randint(30, 60))).isoformat()
        issues.add(source, out[i]["sale_ref"], "future_date", "reject", out[i]["sale_date"])
        rejected.add(out[i]["sale_ref"])
    for i in take(rng, pool, 1):
        out[i]["region"] = clean[i]["region"] + "  "
        issues.add(source, out[i]["sale_ref"], "untrimmed_region", "fix", repr(out[i]["region"]))
    for i in take(rng, pool, 2):
        out.append(dict(out[i]))
        issues.add(source, out[i]["sale_ref"], "duplicate_sale_ref", "drop_duplicate")

    cols = ["sale_ref", "sale_date", "product_name", "region", "quantity", "unit_price", "customer_id"]
    path = SQL_DIR / "02-seed-internal-sales.sql"
    with path.open("w", encoding="utf-8") as f:
        f.write("-- GENERATED by sample_data.py - do not edit by hand.\n")
        f.write("-- Source 3: internal bulk sales. Read directly by the database connector.\n")
        f.write(f"INSERT INTO internal_sales ({', '.join(cols)}) VALUES\n")
        f.write(",\n".join("(" + ", ".join(sql_literal(r[c]) for c in cols) + ")" for r in out))
        f.write(";\n")
    print(f"Generated {len(out)} rows -> {path.relative_to(BASE_DIR)}")

    valid, summary = valid_summary(clean, rejected)
    return valid, {"rows_in_source": len(out), **summary}


# ---------------------------------------------------------------------------
# Feedback -> CSV (keeps the starter's function name and columns)
# ---------------------------------------------------------------------------
def generate_feedback_data(rng, valid_sales, issues, rows=FEEDBACK_ROWS):
    """Generate customer feedback linked to real (valid) sales."""
    source = "feedback_csv"
    channel_for = {"POS": "in-store", "ON": "online", "DB": "email"}
    out, clean_ratings = [], []
    for i in range(1, rows + 1):
        sale = rng.choice(valid_sales)
        fb_date = min(sale["date"] + timedelta(days=rng.randint(0, 5)), END_DATE)
        rating = max(1, min(5, round(rng.gauss(PRODUCTS[sale["product"]][4], 0.9))))
        comments = POSITIVE if rating >= 4 else NEUTRAL if rating == 3 else NEGATIVE
        out.append({
            "feedback_id": f"FB-{i:04d}", "date": fb_date.isoformat(),
            "customer_id": sale["customer_id"], "product": sale["product"], "rating": rating,
            "channel": channel_for[sale["id"].split("-")[0]], "comment": rng.choice(comments),
        })
        clean_ratings.append(rating)

    pool = set(range(rows))
    rejected = set()
    for i in take(rng, pool, 3):
        out[i]["rating"] = rng.choice([0, 6, 7, 10])
        issues.add(source, out[i]["feedback_id"], "rating_out_of_range", "reject", str(out[i]["rating"]))
        rejected.add(i)
    for i in take(rng, pool, 2):
        out[i]["customer_id"] = ""
        issues.add(source, out[i]["feedback_id"], "missing_customer_id", "reject")
        rejected.add(i)
    for i in take(rng, pool, 1):
        out[i]["date"] = "not-a-date"
        issues.add(source, out[i]["feedback_id"], "unparseable_date", "reject")
        rejected.add(i)
    for i in take(rng, pool, 2):
        out[i]["product"] = out[i]["product"].upper()
        issues.add(source, out[i]["feedback_id"], "product_wrong_case", "fix", out[i]["product"])
    for i in take(rng, pool, 3):
        out.append(dict(out[i]))
        issues.add(source, out[i]["feedback_id"], "exact_duplicate_row", "drop_duplicate")

    valid_ratings = [r for idx, r in enumerate(clean_ratings) if idx not in rejected]
    rng.shuffle(out)
    path = DATA_DIR / "sample_feedback.csv"
    with path.open("w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=FEEDBACK_COLUMNS)
        writer.writeheader()
        writer.writerows(out)
    print(f"Generated {len(out)} rows -> {path.relative_to(BASE_DIR)}")
    return {
        "rows_in_source": len(out),
        "expected_valid_rows": len(valid_ratings),
        "expected_avg_rating": round(sum(valid_ratings) / len(valid_ratings), 2),
    }


# ---------------------------------------------------------------------------
# Inventory -> CSV (completes the starter TODO)
# ---------------------------------------------------------------------------
def generate_inventory_data(valid_sales, start_stock=150, reorder_point=50, reorder_qty=120):
    """Weekly stock-on-hand snapshots per product and region, driven by the valid sales."""
    weeks = DAYS // 7  # 12 full weeks + a partial 13th -> 13 snapshots
    sold = defaultdict(int)  # (week, product, region) -> units
    for s in valid_sales:
        week = (s["date"] - START_DATE).days // 7
        sold[(week, s["product"], s["region"])] += s["quantity"]

    rows = []
    for product in PRODUCTS:
        for region in REGIONS:
            stock = start_stock
            for week in range(weeks + 1):
                units = sold[(week, product, region)]
                received = reorder_qty if stock - units < reorder_point else 0
                rows.append({
                    "snapshot_date": (START_DATE + timedelta(weeks=week)).isoformat(),
                    "product": product, "region": region,
                    "stock_on_hand": stock, "units_received": received,
                })
                stock = max(stock - units, 0) + received

    rows.sort(key=lambda r: (r["snapshot_date"], r["product"], r["region"]))
    path = DATA_DIR / "inventory.csv"
    with path.open("w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)
    print(f"Generated {len(rows)} rows -> {path.relative_to(BASE_DIR)}")
    return {"rows_in_source": len(rows)}


# ---------------------------------------------------------------------------
def main(seed=42):
    rng = random.Random(seed)
    for folder in (DATA_DIR, SQL_DIR, EXPECTED_DIR):
        folder.mkdir(exist_ok=True)
    issues = Issues()
    customers = make_customers(rng)

    pos_valid, pos = generate_sales_data(rng, customers, issues)
    online_valid, online = generate_online_orders(rng, customers, issues)
    db_valid, internal = generate_internal_db_sales(rng, customers, issues)
    all_valid = pos_valid + online_valid + db_valid
    feedback = generate_feedback_data(rng, all_valid, issues)
    inventory = generate_inventory_data(all_valid)

    sources = {"pos_csv": pos, "online_api": online, "internal_db": internal,
               "feedback_csv": feedback, "inventory_csv": inventory}
    for name, info in sources.items():
        if name != "inventory_csv":
            info["expected_rejected"] = issues.count(name, "reject")
            info["expected_fixed"] = issues.count(name, "fix")
            info["expected_duplicates_dropped"] = issues.count(name, "drop_duplicate")

    manifest = {
        "generated_by": "data-generator/generator/sample_data.py",
        "seed": seed,
        "date_range": [START_DATE.isoformat(), END_DATE.isoformat()],
        "days": DAYS,
        "products": list(PRODUCTS),
        "regions": list(REGIONS),
        "sources": sources,
        "totals": {
            "expected_valid_sales": len(all_valid),
            "expected_revenue": round(sum(s["total"] for s in all_valid), 2),
            "expected_units": sum(s["quantity"] for s in all_valid),
            "expected_valid_feedback": feedback["expected_valid_rows"],
        },
    }
    (EXPECTED_DIR / "manifest.json").write_text(json.dumps(manifest, indent=2), encoding="utf-8")

    with (EXPECTED_DIR / "injected_issues.csv").open("w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=["source", "record_id", "issue", "expected_action", "detail"])
        writer.writeheader()
        writer.writerows(issues.rows)

    # Guard the project requirements so a future change can't silently break them.
    assert manifest["totals"]["expected_valid_sales"] >= 500, "need 500+ valid sales"
    assert feedback["expected_valid_rows"] >= 200, "need 200+ valid feedback records"
    assert len({s["product"] for s in all_valid}) == 5 and len({s["region"] for s in all_valid}) == 4

    print(f"\nValid sales: {len(all_valid)} | valid feedback: {feedback['expected_valid_rows']} | "
          f"injected issues: {len(issues.rows)} | seed: {seed}")
    print("Answer keys -> expected/manifest.json, expected/injected_issues.csv")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Generate InsightFlow sample data")
    parser.add_argument("--seed", type=int, default=42)
    main(parser.parse_args().seed)