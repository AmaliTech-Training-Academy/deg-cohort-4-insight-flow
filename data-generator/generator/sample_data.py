"""Generate sample data for InsightFlow retail analytics.

Data Engineer C - Data Quality & Sample Data.

One run builds ONE reproducible dataset (fixed seed + fixed dates + pinned Faker version)
and splits it across the sources, so no sale exists in two sources:

    Source 1  POS (CSV)            files/sample_sales.csv               300 in-store sales
    Source 2  Online store (API)   source_db/03-seed-online-orders.sql  150 orders (JSONB),
                                   served to the pipeline by the mock orders REST API
    Source 3  Internal DB          source_db/02-seed-internal-sales.sql 100 bulk business sales
                                   source_db/04-seed-customers.sql      300 customers (CRM)

Plus:
    files/products.csv             product catalogue (5 real products)
    files/sample_feedback.csv      220 customer feedback records, linked to a sale
    files/inventory.csv            weekly stock per product and region (13 weeks)
    expected/injected_issues.csv   every deliberately bad record and the expected action
    expected/manifest.json         expected counts and totals per source (reconciliation key)

About 5% of each source is deliberately dirty. Even after rejecting those records the
dataset keeps 500+ valid sales and 200+ valid feedback records over 90 days, 5 products
and 4 regions. Everything is built and checked in memory first, then written to disk.

Usage (from the repo root):
    pip install -r data-generator/requirements.txt
    python data-generator/generator/sample_data.py            # default seed 42
    python data-generator/generator/sample_data.py --seed 7   # other, still reproducible data
"""
import argparse
import csv
import json
import random
import re
import unicodedata
from collections import defaultdict
from datetime import date, datetime, timedelta
from pathlib import Path

from faker import Faker

# ---------------------------------------------------------------------------
# Reference data (shared by every source)
# ---------------------------------------------------------------------------
CURRENCY = "USD"
PRODUCTS = {
    # name:                   (sku,             category,      approx. price, popularity, avg rating)
    "Samsung Galaxy A15":     ("SKU-SAM-A15",   "Smartphones", 180.00,        0.26,       4.1),
    "Tecno Spark 20":         ("SKU-TEC-SP20",  "Smartphones", 130.00,        0.30,       3.8),
    "HP 250 G9 Laptop":       ("SKU-HP-250G9",  "Laptops",     450.00,        0.12,       4.3),
    "JBL Flip 6 Speaker":     ("SKU-JBL-FLIP6", "Audio",       120.00,        0.17,       4.5),
    "Anker PowerCore 20000":  ("SKU-ANK-PC20K", "Accessories", 45.00,         0.15,       3.4),
}
UNKNOWN_PRODUCT = ("iPhone 15 Pro", "SKU-APL-IP15P")   # not sold by this business
REGIONS = {
    # name:            (country, phone prefix, weight)
    "Ghana-Accra":     ("Ghana",  "+233", 0.30),
    "Ghana-Kumasi":    ("Ghana",  "+233", 0.20),
    "Rwanda-Kigali":   ("Rwanda", "+250", 0.32),
    "Rwanda-Huye":     ("Rwanda", "+250", 0.18),
}
END_DATE = date(2026, 12, 13)                      # fixed, so every laptop gets the same data
DAYS = 90
START_DATE = END_DATE - timedelta(days=DAYS - 1)   # 2026-09-15
FUTURE_DATE = date(2099, 1, 1)                     # "after the dataset end", stays future forever

POS_ROWS, ONLINE_ROWS, DB_ROWS, FEEDBACK_ROWS = 300, 150, 100, 220
INDIVIDUAL_CUSTOMERS, BUSINESS_CUSTOMERS = 260, 40
BULK_DISCOUNT = 0.90                               # business bulk orders get 10% off list price
START_STOCK, REORDER_POINT, REORDER_QTY = 120, 40, 100

# data-generator/generator/sample_data.py -> parents[1] is data-generator/
BASE_DIR = Path(__file__).resolve().parents[1]
DATA_DIR = BASE_DIR / "files"         # CSV files
SQL_DIR = BASE_DIR / "source_db"      # seeds for the postgres-source container
EXPECTED_DIR = BASE_DIR / "expected"  # answer keys for validation, QA and reconciliation

POSITIVE = ["Great product", "Excellent service", "Would recommend", "Good value for money"]
NEUTRAL = ["Average experience", "Okay overall", ""]       # an empty comment is valid
NEGATIVE = ["Needs improvement", "Not satisfied", "Delivery was slow", "Stopped working quickly"]

# Faker has no Kinyarwanda locale, so Rwandan names are drawn (with Faker's seeded random)
# from these common first names and surnames.
RW_FIRST = ["Jean", "Aline", "Eric", "Claudine", "Patrick", "Diane", "Emmanuel", "Grace",
            "Olivier", "Josiane", "Didier", "Chantal", "Innocent", "Sandrine", "Fabrice",
            "Divine", "Yves", "Clarisse", "Thierry", "Esther"]
RW_LAST = ["Uwimana", "Mugisha", "Niyonzima", "Habimana", "Uwase", "Iradukunda", "Nshimiyimana",
           "Mukamana", "Ndayisaba", "Ishimwe", "Hakizimana", "Uwamahoro", "Niyonsenga",
           "Tuyishime", "Bizimana", "Mutoni", "Nkurunziza", "Ingabire", "Kamanzi", "Gasana"]


class Issues:
    """Collects every deliberately bad record so QA and reconciliation have an answer key."""

    def __init__(self):
        self.rows = []

    def add(self, source, record_id, issue, action, detail=""):
        self.rows.append({"source": source, "record_id": record_id, "issue": issue,
                          "expected_action": action, "detail": "" if detail is None else str(detail)})

    def count(self, source, action):
        return sum(1 for r in self.rows if r["source"] == source and r["expected_action"] == action)


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------
def make_fakers(seed):
    ghana = Faker("tw_GH")
    rwanda = Faker("en_US")
    business = Faker("en_US")
    for i, fake in enumerate((ghana, rwanda, business)):
        fake.seed_instance(seed + i)
    return ghana, rwanda, business


def weighted(rng, mapping, weight_index):
    names = list(mapping)
    return rng.choices(names, [mapping[n][weight_index] for n in names])[0]


def email_for(name, n):
    """first.last1234@example.com - ASCII only; example.com is reserved, never a real inbox."""
    text = name.lower().replace("ɔ", "o").replace("ɛ", "e")
    text = unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode()
    local = ".".join(re.findall(r"[a-z0-9]+", text))
    return f"{local}{n}@example.com"


def make_customers(rng, seed):
    """Customer master (CRM). Individuals buy in store/online, businesses buy in bulk."""
    ghana, rwanda, business = make_fakers(seed)
    customer_ids = rng.sample(range(1000, 10000), INDIVIDUAL_CUSTOMERS + BUSINESS_CUSTOMERS)
    customers = []
    for n, cid in enumerate(customer_ids):
        region = weighted(rng, REGIONS, 2)
        country, prefix, _ = REGIONS[region]
        if n < INDIVIDUAL_CUSTOMERS:
            segment = "Individual"
            if country == "Ghana":
                name = f"{ghana.first_name()} {ghana.last_name()}"
            else:
                name = f"{rwanda.random_element(RW_FIRST)} {rwanda.random_element(RW_LAST)}"
        else:
            segment = "Business"
            name = business.company()
        local = "7" + rng.choice("2389") if country == "Rwanda" else rng.choice(["24", "54", "20", "50"])
        customers.append({
            "customer_id": cid,
            "customer_name": name,
            "segment": segment,
            "email": email_for(name, cid),
            "phone": f"{prefix} {local}{rng.randint(1000000, 9999999)}",
            "region": region,
            "signup_date": (date(2024, 1, 1) + timedelta(days=rng.randint(0, 600))).isoformat(),
        })
    return customers


def pick_date(rng):
    """A day in the window; sales slowly grow over time and weekends are busier."""
    weights = []
    for d in range(DAYS):
        w = 1 + 0.4 * d / (DAYS - 1)
        if (START_DATE + timedelta(days=d)).weekday() >= 5:
            w *= 1.3
        weights.append(w)
    return START_DATE + timedelta(days=rng.choices(range(DAYS), weights)[0])


def make_sales(rng, n, prefix, buyers, qty_range, price_factor=1.0, hours=(8, 20)):
    """Clean canonical sales. Each source formats these differently afterwards."""
    sales = []
    for i in range(1, n + 1):
        product = weighted(rng, PRODUCTS, 3)
        customer = rng.choice(buyers)
        # most people buy in their home region, some while travelling
        region = customer["region"] if rng.random() < 0.85 else weighted(rng, REGIONS, 2)
        qty = rng.randint(*qty_range)
        price = round(PRODUCTS[product][2] * price_factor, 2)
        day = pick_date(rng)
        sales.append({
            "id": f"{prefix}-{i:04d}",
            "date": day,
            "ts": datetime(day.year, day.month, day.day, rng.randint(*hours),
                           rng.randint(0, 59), rng.randint(0, 59)),
            "product": product,
            "region": region,
            "quantity": qty,
            "unit_price": price,
            "customer": customer,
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


def insert_sql(header, table, cols, rows):
    values = ",\n".join("(" + ", ".join(sql_literal(r[c]) for c in cols) + ")" for r in rows)
    return f"{header}INSERT INTO {table} ({', '.join(cols)}) VALUES\n{values};\n"


def summary(clean, rejected_ids, rows_in_source):
    valid = [s for s in clean if s["id"] not in rejected_ids]
    return valid, {
        "rows_in_source": rows_in_source,
        "expected_valid_rows": len(valid),
        "expected_revenue": round(sum(s["total"] for s in valid), 2),
        "expected_units": sum(s["quantity"] for s in valid),
    }


# ---------------------------------------------------------------------------
# Source 1: POS sales -> CSV
# ---------------------------------------------------------------------------
def build_pos_sales(rng, buyers, issues):
    source = "pos_csv"
    clean = make_sales(rng, POS_ROWS, "POS", buyers, qty_range=(1, 3))
    out = [{
        "sale_id": s["id"], "date": s["date"].isoformat(), "product": s["product"],
        "region": s["region"], "quantity": s["quantity"], "unit_price": f"{s['unit_price']:.2f}",
        "customer_id": s["customer"]["customer_id"], "total": f"{s['total']:.2f}",
    } for s in clean]

    pool, rejected = set(range(POS_ROWS)), set()
    for i in take(rng, pool, 3):
        out[i]["date"] = clean[i]["date"].strftime("%d/%m/%Y")
        issues.add(source, out[i]["sale_id"], "non_iso_date_format", "fix", out[i]["date"])
    for i in take(rng, pool, 2):
        out[i]["date"] = "not-a-date"
        issues.add(source, out[i]["sale_id"], "unparseable_date", "reject", "not-a-date")
        rejected.add(out[i]["sale_id"])
    for i in take(rng, pool, 2):
        out[i]["quantity"] = "three"
        issues.add(source, out[i]["sale_id"], "non_numeric_quantity", "reject", "three")
        rejected.add(out[i]["sale_id"])
    for i in take(rng, pool, 2):
        out[i]["product"] = ""
        issues.add(source, out[i]["sale_id"], "missing_product", "reject")
        rejected.add(out[i]["sale_id"])
    for i in take(rng, pool, 3):
        out[i]["product"] = f"  {clean[i]['product'].lower()} "
        issues.add(source, out[i]["sale_id"], "untidy_product_name", "fix", out[i]["product"])
    for i in take(rng, pool, 2):
        out[i]["total"] = ""
        issues.add(source, out[i]["sale_id"], "missing_total", "fix", "recompute quantity x unit_price")
    for i in take(rng, pool, 3):
        out.append(dict(out[i]))
        issues.add(source, out[i]["sale_id"], "exact_duplicate_row", "drop_duplicate")

    rng.shuffle(out)
    valid, info = summary(clean, rejected, len(out))
    return out, valid, info


# ---------------------------------------------------------------------------
# Source 2: Online orders -> JSONB rows (served by the mock REST API)
# ---------------------------------------------------------------------------
def build_online_orders(rng, buyers, issues):
    source = "online_api"
    clean = make_sales(rng, ONLINE_ROWS, "ON", buyers, qty_range=(1, 2), hours=(0, 23))
    orders = [{
        "order_id": s["id"],
        "ordered_at": s["ts"].strftime("%Y-%m-%dT%H:%M:%SZ"),     # UTC
        "status": "completed",
        "customer": {"id": s["customer"]["customer_id"], "name": s["customer"]["customer_name"],
                     "email": s["customer"]["email"]},
        "item": {"sku": PRODUCTS[s["product"]][0], "name": s["product"],
                 "qty": s["quantity"], "price": s["unit_price"]},
        "shipping_region": s["region"],
        "order_total": s["total"],
    } for s in clean]

    pool, rejected = set(range(ONLINE_ROWS)), set()
    for i in take(rng, pool, 2):                     # key removed, not set to null
        del orders[i]["shipping_region"]
        issues.add(source, orders[i]["order_id"], "missing_shipping_region", "reject")
        rejected.add(orders[i]["order_id"])
    for i in take(rng, pool, 2):
        orders[i]["item"]["name"], orders[i]["item"]["sku"] = UNKNOWN_PRODUCT
        issues.add(source, orders[i]["order_id"], "unknown_product", "reject", UNKNOWN_PRODUCT[0])
        rejected.add(orders[i]["order_id"])
    for i in take(rng, pool, 1):
        orders[i]["customer"]["id"] = None
        issues.add(source, orders[i]["order_id"], "missing_customer_id", "reject")
        rejected.add(orders[i]["order_id"])
    for i in take(rng, pool, 2):
        orders[i]["order_total"] = round(clean[i]["total"] * 1.5, 2)
        issues.add(source, orders[i]["order_id"], "total_mismatch", "fix",
                   f"sent {orders[i]['order_total']}, correct {clean[i]['total']}")
    for i in take(rng, pool, 2):
        orders[i]["shipping_region"] = clean[i]["region"].lower()
        issues.add(source, orders[i]["order_id"], "region_wrong_case", "fix", orders[i]["shipping_region"])
    for i in take(rng, pool, 2):
        orders.append(json.loads(json.dumps(orders[i])))
        issues.add(source, orders[i]["order_id"], "duplicate_order_id", "drop_duplicate")

    orders.sort(key=lambda o: o["ordered_at"])
    valid, info = summary(clean, rejected, len(orders))
    return orders, valid, info


# ---------------------------------------------------------------------------
# Source 3a: Internal bulk business sales -> internal_sales table
# ---------------------------------------------------------------------------
def build_internal_sales(rng, buyers, issues):
    source = "internal_db"
    clean = make_sales(rng, DB_ROWS, "DB", buyers, qty_range=(5, 30), price_factor=BULK_DISCOUNT)
    out = [{
        "sale_ref": s["id"], "sale_date": s["date"].isoformat(), "product_name": s["product"],
        "region": s["region"], "quantity": s["quantity"], "unit_price": s["unit_price"],
        "customer_id": s["customer"]["customer_id"],
    } for s in clean]

    pool, rejected = set(range(DB_ROWS)), set()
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
        issues.add(source, out[i]["sale_ref"], "negative_quantity", "reject", out[i]["quantity"])
        rejected.add(out[i]["sale_ref"])
    for i in take(rng, pool, 1):
        out[i]["sale_date"] = FUTURE_DATE.isoformat()
        issues.add(source, out[i]["sale_ref"], "date_after_dataset_end", "reject", out[i]["sale_date"])
        rejected.add(out[i]["sale_ref"])
    for i in take(rng, pool, 1):
        out[i]["region"] = clean[i]["region"] + "  "
        issues.add(source, out[i]["sale_ref"], "untrimmed_region", "fix", out[i]["region"])
    for i in take(rng, pool, 2):
        out.append(dict(out[i]))
        issues.add(source, out[i]["sale_ref"], "duplicate_sale_ref", "drop_duplicate")

    valid, info = summary(clean, rejected, len(out))
    return out, valid, info


# ---------------------------------------------------------------------------
# Source 3b: Customers (CRM) -> customers table
# ---------------------------------------------------------------------------
def build_customer_rows(rng, customers, issues):
    source = "customers_db"
    out = [dict(c) for c in customers]
    pool = set(range(len(out)))
    for i in take(rng, pool, 2):
        out[i]["email"] = out[i]["email"].replace("@", "")
        issues.add(source, out[i]["customer_id"], "invalid_email", "fix", out[i]["email"])
    individuals = {i for i in pool if out[i]["segment"] == "Individual"}   # title case suits people
    for i in take(rng, individuals, 2):
        pool.discard(i)
        out[i]["customer_name"] = f"  {out[i]['customer_name'].upper()} "
        issues.add(source, out[i]["customer_id"], "untidy_customer_name", "fix", out[i]["customer_name"])
    for i in take(rng, pool, 2):
        out.append(dict(out[i]))
        issues.add(source, out[i]["customer_id"], "duplicate_customer", "drop_duplicate")
    info = {"rows_in_source": len(out), "expected_valid_rows": len(customers),
            "expected_individuals": sum(c["segment"] == "Individual" for c in customers),
            "expected_businesses": sum(c["segment"] == "Business" for c in customers)}
    return out, info


# ---------------------------------------------------------------------------
# Feedback -> CSV, each record linked to one valid sale
# ---------------------------------------------------------------------------
def build_feedback(rng, valid_sales, issues):
    source = "feedback_csv"
    channel_for = {"POS": "in-store", "ON": "online", "DB": "email"}
    out, ratings = [], []
    for i in range(1, FEEDBACK_ROWS + 1):
        sale = rng.choice(valid_sales)
        fb_date = min(sale["date"] + timedelta(days=rng.randint(0, 5)), END_DATE)
        rating = max(1, min(5, round(rng.gauss(PRODUCTS[sale["product"]][4], 0.9))))
        comments = POSITIVE if rating >= 4 else NEUTRAL if rating == 3 else NEGATIVE
        out.append({
            "feedback_id": f"FB-{i:04d}", "sale_ref": sale["id"], "date": fb_date.isoformat(),
            "customer_id": sale["customer"]["customer_id"], "product": sale["product"],
            "rating": rating, "channel": channel_for[sale["id"].split("-")[0]],
            "comment": rng.choice(comments),
        })
        ratings.append(rating)

    pool, rejected = set(range(FEEDBACK_ROWS)), set()
    for i in take(rng, pool, 3):
        out[i]["rating"] = rng.choice([0, 6, 7, 10])
        issues.add(source, out[i]["feedback_id"], "rating_out_of_range", "reject", out[i]["rating"])
        rejected.add(i)
    for i in take(rng, pool, 2):
        out[i]["customer_id"] = ""
        issues.add(source, out[i]["feedback_id"], "missing_customer_id", "reject")
        rejected.add(i)
    for i in take(rng, pool, 1):
        out[i]["date"] = "not-a-date"
        issues.add(source, out[i]["feedback_id"], "unparseable_date", "reject", "not-a-date")
        rejected.add(i)
    for i in take(rng, pool, 2):
        out[i]["product"] = out[i]["product"].upper()
        issues.add(source, out[i]["feedback_id"], "product_wrong_case", "fix", out[i]["product"])
    for i in take(rng, pool, 3):
        out.append(dict(out[i]))
        issues.add(source, out[i]["feedback_id"], "exact_duplicate_row", "drop_duplicate")

    valid_ratings = [r for n, r in enumerate(ratings) if n not in rejected]
    rng.shuffle(out)
    return out, {
        "rows_in_source": len(out),
        "expected_valid_rows": len(valid_ratings),
        "expected_avg_rating": round(sum(valid_ratings) / len(valid_ratings), 2),
    }


# ---------------------------------------------------------------------------
# Inventory -> CSV, consistent with the valid sales (never negative)
# ---------------------------------------------------------------------------
def build_inventory(valid_sales):
    """One row per week, product and region.

    opening_stock  stock at the start of the week
    units_received delivered at the start of the week, before that week's sales
    units_sold     valid sales of that week
    closing_stock  opening_stock + units_received - units_sold (never negative)
    """
    weeks = DAYS // 7 + 1                      # 13 weekly snapshots (the last week is partial)
    sold = defaultdict(int)
    for s in valid_sales:
        sold[((s["date"] - START_DATE).days // 7, s["product"], s["region"])] += s["quantity"]

    rows = []
    for product in PRODUCTS:
        for region in REGIONS:
            stock = START_STOCK
            for week in range(weeks):
                units = sold[(week, product, region)]
                received = 0
                while stock + received - units < REORDER_POINT:
                    received += REORDER_QTY
                closing = stock + received - units
                assert closing >= 0, f"negative stock: {product} {region} week {week}"
                rows.append({
                    "snapshot_date": (START_DATE + timedelta(weeks=week)).isoformat(),
                    "product": product, "region": region, "opening_stock": stock,
                    "units_received": received, "units_sold": units, "closing_stock": closing,
                })
                stock = closing
    rows.sort(key=lambda r: (r["snapshot_date"], r["product"], r["region"]))
    return rows


# ---------------------------------------------------------------------------
# Writers
# ---------------------------------------------------------------------------
def write_csv(path, rows):
    with path.open("w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)
    print(f"Wrote {len(rows):>4} rows -> {path.relative_to(BASE_DIR)}")


def write_text(path, text, rows):
    path.write_text(text, encoding="utf-8", newline="\n")   # same bytes on Windows, Mac and Linux
    print(f"Wrote {rows:>4} rows -> {path.relative_to(BASE_DIR)}")


# ---------------------------------------------------------------------------
def main(seed=42):
    rng = random.Random(seed)
    issues = Issues()

    # 1. Build everything in memory
    customers = make_customers(rng, seed)
    individuals = [c for c in customers if c["segment"] == "Individual"]
    businesses = [c for c in customers if c["segment"] == "Business"]

    pos_rows, pos_valid, pos = build_pos_sales(rng, individuals, issues)
    orders, online_valid, online = build_online_orders(rng, individuals, issues)
    db_rows, db_valid, internal = build_internal_sales(rng, businesses, issues)
    customer_rows, crm = build_customer_rows(rng, customers, issues)
    all_valid = pos_valid + online_valid + db_valid
    feedback_rows, feedback = build_feedback(rng, all_valid, issues)
    inventory_rows = build_inventory(all_valid)

    sources = {"pos_csv": pos, "online_api": online, "internal_db": internal,
               "customers_db": crm, "feedback_csv": feedback,
               "inventory_csv": {"rows_in_source": len(inventory_rows)}}
    for name, info in sources.items():
        if name != "inventory_csv":
            info["expected_rejected"] = issues.count(name, "reject")
            info["expected_fixed"] = issues.count(name, "fix")
            info["expected_duplicates_dropped"] = issues.count(name, "drop_duplicate")

    # 2. Check the project requirements BEFORE writing anything
    assert len(all_valid) >= 500, "need 500+ valid sales"
    assert feedback["expected_valid_rows"] >= 200, "need 200+ valid feedback records"
    assert {s["product"] for s in all_valid} == set(PRODUCTS), "need all 5 products"
    assert {s["region"] for s in all_valid} == set(REGIONS), "need all 4 regions"
    assert min(s["date"] for s in all_valid) >= START_DATE and max(s["date"] for s in all_valid) <= END_DATE
    assert len({c["customer_id"] for c in customers}) == len(customers), "customer ids must be unique"

    manifest = {
        "generated_by": "data-generator/generator/sample_data.py",
        "seed": seed,
        "currency": CURRENCY,
        "timezone": "UTC (online ordered_at); POS and internal dates are business dates",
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
            "expected_customers": len(customers),
        },
    }

    # 3. Write
    for folder in (DATA_DIR, SQL_DIR, EXPECTED_DIR):
        folder.mkdir(exist_ok=True)
    write_csv(DATA_DIR / "products.csv", [
        {"product_name": n, "sku": p[0], "category": p[1], "list_price": f"{p[2]:.2f}", "currency": CURRENCY}
        for n, p in PRODUCTS.items()])
    write_csv(DATA_DIR / "sample_sales.csv", pos_rows)
    write_csv(DATA_DIR / "sample_feedback.csv", feedback_rows)
    write_csv(DATA_DIR / "inventory.csv", inventory_rows)

    header = "-- GENERATED by sample_data.py - do not edit by hand.\n"
    write_text(SQL_DIR / "02-seed-internal-sales.sql", insert_sql(
        header + "-- Source 3: internal bulk sales. Read directly by the database connector.\n",
        "internal_sales",
        ["sale_ref", "sale_date", "product_name", "region", "quantity", "unit_price", "customer_id"],
        db_rows), len(db_rows))
    write_text(SQL_DIR / "03-seed-online-orders.sql",
               header + "-- Source 2: online store orders. Read ONLY through the mock orders REST API.\n"
               "INSERT INTO online_store.orders (payload) VALUES\n"
               + ",\n".join(f"({sql_literal(json.dumps(o))}::jsonb)" for o in orders) + ";\n",
               len(orders))
    write_text(SQL_DIR / "04-seed-customers.sql", insert_sql(
        header + "-- Source 3: customer master (CRM). Read directly by the database connector.\n",
        "customers",
        ["customer_id", "customer_name", "segment", "email", "phone", "region", "signup_date"],
        customer_rows), len(customer_rows))

    (EXPECTED_DIR / "manifest.json").write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8",
                                                newline="\n")
    write_csv(EXPECTED_DIR / "injected_issues.csv", issues.rows)

    print(f"\nValid sales: {len(all_valid)} | valid feedback: {feedback['expected_valid_rows']} | "
          f"customers: {len(customers)} | injected issues: {len(issues.rows)} | seed: {seed}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Generate InsightFlow sample data")
    parser.add_argument("--seed", type=int, default=42)
    main(parser.parse_args().seed)