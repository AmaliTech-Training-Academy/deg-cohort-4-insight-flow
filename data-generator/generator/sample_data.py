"""Generate sample data for InsightFlow, following the Team 2 staging contract (v1).

Data Engineer C - Data Quality & Sample Data.

One run builds ONE reproducible dataset (fixed seed + fixed dates) for the contract's
four sources. Good and deliberately bad rows are mixed, exactly as a real source would
deliver them; validation (validate_run) has to find the bad ones.

    source_name    file                                   rows
    pos_csv        files/pos_sales.csv                    in-store sales
    orders_api     files/online_orders.json               online orders, served by the mock API
    inventory_db   source_db/02-seed-inventory.sql        weekly stock (postgres-source)
    feedback_csv   files/feedback.csv                     customer feedback

Plus:
    reference/products.csv        P001-P005 (contract reference values)
    reference/regions.csv         GH-ACC, GH-KUM, RW-KGL, RW-HUY
    expected/injected_issues.csv  every bad row, the contract rule it breaks and the action
    expected/manifest.json        expected raw / rejected / loaded counts and totals per source

Only the Python standard library is used. Run from the repo root:
    python data-generator/generator/sample_data.py            # default seed 42
    python data-generator/generator/sample_data.py --seed 7   # other, still reproducible data
"""
import argparse
import csv
import json
import random
from collections import defaultdict
from datetime import date, timedelta
from pathlib import Path

# ---------------------------------------------------------------------------
# Reference values (staging contract, page 2)
# ---------------------------------------------------------------------------
PRODUCTS = {
    # code:  (name,          category,   unit_price, unit_cost, stocked, popularity)
    "P001": ("Widget A",    "Widgets",  24.50,      12.00,     True,    0.28),
    "P002": ("Widget B",    "Widgets",  35.00,      18.00,     True,    0.24),
    "P003": ("Gadget X",    "Gadgets",  49.90,      27.50,     True,    0.20),
    "P004": ("Gadget Y",    "Gadgets",  79.00,      41.00,     True,    0.16),
    "P005": ("Service Pro", "Services", 120.00,     None,      False,   0.12),   # a service: no stock
}
REGIONS = {
    # code:    (name,            country,  weight)
    "GH-ACC": ("Ghana-Accra",   "Ghana",  0.30),
    "GH-KUM": ("Ghana-Kumasi",  "Ghana",  0.20),
    "RW-KGL": ("Rwanda-Kigali", "Rwanda", 0.32),
    "RW-HUY": ("Rwanda-Huye",   "Rwanda", 0.18),
}
CURRENCY = "USD"
END_DATE = date(2026, 12, 13)                      # fixed: the data never moves with "today"
DAYS = 90
START_DATE = END_DATE - timedelta(days=DAYS - 1)   # 2026-09-15
FUTURE_DATE = date(2099, 1, 1)                     # "after the dataset end", stays future forever
CUSTOMER_IDS = (1000, 9999)                        # contract: same customer across all sources

POS_ROWS, ORDER_ROWS, FEEDBACK_ROWS, CUSTOMERS = 340, 190, 220, 300
START_STOCK, REORDER_POINT, REORDER_QTY = 120, 40, 100

BASE_DIR = Path(__file__).resolve().parents[1]     # data-generator/
FILES_DIR = BASE_DIR / "files"
REFERENCE_DIR = BASE_DIR / "reference"
SQL_DIR = BASE_DIR / "source_db"
EXPECTED_DIR = BASE_DIR / "expected"

POSITIVE = ["Great product", "Excellent service", "Would recommend", "Good value for money"]
NEUTRAL = ["Average experience", "Okay overall", ""]       # an empty comment is valid
NEGATIVE = ["Needs improvement", "Not satisfied", "Delivery was slow", "Stopped working quickly"]


class Issues:
    """Every deliberately bad row: the answer key for validate_run and QA.

    rule follows staging.rejected_records.rule; action is 'reject' (row goes to
    rejected_records) or 'fix' (row is standardised and loaded).
    """

    def __init__(self):
        self.rows = []

    def add(self, source, record_id, rule, action, detail=""):
        self.rows.append({"source_name": source, "source_record_id": record_id, "rule": rule,
                          "expected_action": action, "detail": "" if detail is None else str(detail)})

    def count(self, source, action):
        return sum(1 for r in self.rows if r["source_name"] == source and r["expected_action"] == action)


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------
def weighted(rng, mapping, index):
    keys = list(mapping)
    return rng.choices(keys, [mapping[k][index] for k in keys])[0]


def pick_date(rng):
    """A day in the window; sales slowly grow over time and weekends are busier."""
    weights = []
    for d in range(DAYS):
        w = 1 + 0.4 * d / (DAYS - 1)
        if (START_DATE + timedelta(days=d)).weekday() >= 5:
            w *= 1.3
        weights.append(w)
    return START_DATE + timedelta(days=rng.choices(range(DAYS), weights)[0])


def make_sales(rng, n, id_prefix, customers, qty_range):
    """Clean sale lines (one product each). Each source formats them its own way."""
    sales = []
    for i in range(1, n + 1):
        code = weighted(rng, PRODUCTS, 5)
        qty = 1 if code == "P005" else rng.randint(*qty_range)     # one service at a time
        sales.append({
            "id": f"{id_prefix}{i:06d}",
            "date": pick_date(rng),
            "product_code": code,
            "region_code": weighted(rng, REGIONS, 2),
            "customer_id": rng.choice(customers),
            "quantity": qty,
            "unit_price": PRODUCTS[code][2],
        })
    return sales


def take(rng, pool, k):
    """Pick k distinct indexes and remove them from the pool: one problem per row."""
    chosen = rng.sample(sorted(pool), k)
    pool.difference_update(chosen)
    return chosen


def money(x):
    return f"{x:.2f}"


def sql_literal(value):
    if value is None:
        return "NULL"
    if isinstance(value, (int, float)):
        return str(value)
    return "'" + str(value).replace("'", "''") + "'"


def sales_summary(clean, rejected_ids, raw_rows, rejected_rows):
    loaded = [s for s in clean if s["id"] not in rejected_ids]
    return loaded, {
        "raw_rows": raw_rows,
        "expected_rejected": rejected_rows,
        "expected_loaded": raw_rows - rejected_rows,
        "expected_revenue": round(sum(s["quantity"] * s["unit_price"] for s in loaded), 2),
        "expected_units": sum(s["quantity"] for s in loaded),
    }


# ---------------------------------------------------------------------------
# pos_csv: staging.raw_pos_sales (source_record_id = sale_id)
# ---------------------------------------------------------------------------
def build_pos_sales(rng, customers, issues):
    src = "pos_csv"
    clean = make_sales(rng, POS_ROWS, "S", customers, (1, 5))
    out = [{"sale_id": s["id"], "sale_date": s["date"].isoformat(), "product_code": s["product_code"],
            "region_code": s["region_code"], "customer_id": str(s["customer_id"]),
            "quantity": str(s["quantity"]), "unit_price": money(s["unit_price"])} for s in clean]

    pool, rejected = set(range(POS_ROWS)), set()

    def reject(i, rule, detail=""):
        issues.add(src, out[i]["sale_id"], rule, "reject", detail)
        rejected.add(out[i]["sale_id"])

    for i in take(rng, pool, 3):
        out[i]["sale_date"] = clean[i]["date"].strftime("%d/%m/%Y")
        issues.add(src, out[i]["sale_id"], "date_format", "fix", out[i]["sale_date"])
    for i in take(rng, pool, 2):
        out[i]["sale_date"] = "not-a-date"
        reject(i, "invalid_date", "not-a-date")
    for i in take(rng, pool, 2):
        out[i]["quantity"] = "three"
        reject(i, "invalid_number", "three")
    for i in take(rng, pool, 2):
        out[i]["product_code"] = ""
        reject(i, "missing_value", "product_code")
    for i in take(rng, pool, 1):
        out[i]["region_code"] = "GH-XXX"
        reject(i, "unknown_code", "GH-XXX")
    for i in take(rng, pool, 1):
        out[i]["unit_price"] = money(-clean[i]["unit_price"])
        reject(i, "out_of_range", out[i]["unit_price"])
    for i in take(rng, pool, 1):
        out[i]["customer_id"] = ""
        reject(i, "missing_value", "customer_id")
    for i in take(rng, pool, 3):
        out[i]["product_code"] = f" {clean[i]['product_code'].lower()} "
        issues.add(src, out[i]["sale_id"], "code_format", "fix", out[i]["product_code"])
    dup_rows = []
    for i in take(rng, pool, 3):
        dup_rows.append(dict(out[i]))
        issues.add(src, out[i]["sale_id"], "duplicate", "reject", "second copy of the row")

    out += dup_rows
    rng.shuffle(out)
    loaded, info = sales_summary(clean, rejected, len(out), len(rejected) + len(dup_rows))
    return out, loaded, info


# ---------------------------------------------------------------------------
# orders_api: staging.raw_online_orders (source_record_id = order_id)
# ---------------------------------------------------------------------------
def build_online_orders(rng, customers, issues):
    src = "orders_api"
    clean = make_sales(rng, ORDER_ROWS, "O", customers, (1, 3))
    out = [{"order_id": s["id"], "order_date": s["date"].isoformat(), "product_code": s["product_code"],
            "region_code": s["region_code"], "customer_id": s["customer_id"], "quantity": s["quantity"],
            "unit_price": s["unit_price"], "order_status": "completed"} for s in clean]

    pool, rejected = set(range(ORDER_ROWS)), set()

    def reject(i, rule, detail=""):
        issues.add(src, out[i]["order_id"], rule, "reject", detail)
        rejected.add(out[i]["order_id"])

    for i in take(rng, pool, 2):                       # key removed, not null: read with .get()
        del out[i]["region_code"]
        reject(i, "missing_value", "region_code key missing")
    for i in take(rng, pool, 2):
        out[i]["product_code"] = "P999"
        reject(i, "unknown_code", "P999")
    for i in take(rng, pool, 1):
        out[i]["quantity"] = 0
        reject(i, "out_of_range", "quantity 0")
    for i in take(rng, pool, 1):
        out[i]["customer_id"] = 123
        reject(i, "out_of_range", "customer_id 123")
    for i in take(rng, pool, 1):
        out[i]["order_date"] = FUTURE_DATE.isoformat()
        reject(i, "date_out_of_range", out[i]["order_date"])
    for i in take(rng, pool, 2):
        out[i]["region_code"] = clean[i]["region_code"].lower()
        issues.add(src, out[i]["order_id"], "code_format", "fix", out[i]["region_code"])
    dup_rows = []
    for i in take(rng, pool, 2):                       # the API sends the same order twice
        dup_rows.append(json.loads(json.dumps(out[i])))
        issues.add(src, out[i]["order_id"], "duplicate", "reject", "order sent twice")

    out += dup_rows
    out.sort(key=lambda o: (o["order_date"], o["order_id"]))
    loaded, info = sales_summary(clean, rejected, len(out), len(rejected) + len(dup_rows))
    return out, loaded, info


# ---------------------------------------------------------------------------
# feedback_csv: staging.raw_feedback (source_record_id = feedback_id)
# ---------------------------------------------------------------------------
def build_feedback(rng, loaded_sales, issues):
    src = "feedback_csv"
    out, ratings = [], []
    for i in range(1, FEEDBACK_ROWS + 1):
        sale = rng.choice(loaded_sales)
        fb_date = min(sale["date"] + timedelta(days=rng.randint(0, 5)), END_DATE)
        avg = {"P001": 4.2, "P002": 3.8, "P003": 4.4, "P004": 3.3, "P005": 3.9}[sale["product_code"]]
        rating = max(1, min(5, round(rng.gauss(avg, 0.9))))
        comments = POSITIVE if rating >= 4 else NEUTRAL if rating == 3 else NEGATIVE
        out.append({"feedback_id": f"F{i:06d}", "feedback_date": fb_date.isoformat(),
                    "customer_id": str(sale["customer_id"]), "product_code": sale["product_code"],
                    "rating": str(rating), "channel": "in_store" if sale["id"][0] == "S" else "online",
                    "comment": rng.choice(comments)})
        ratings.append(rating)

    pool, rejected = set(range(FEEDBACK_ROWS)), set()
    for i in take(rng, pool, 3):
        out[i]["rating"] = str(rng.choice([0, 6, 7, 10]))
        issues.add(src, out[i]["feedback_id"], "out_of_range", "reject", f"rating {out[i]['rating']}")
        rejected.add(i)
    for i in take(rng, pool, 2):
        out[i]["customer_id"] = ""
        issues.add(src, out[i]["feedback_id"], "missing_value", "reject", "customer_id")
        rejected.add(i)
    for i in take(rng, pool, 1):
        out[i]["feedback_date"] = "not-a-date"
        issues.add(src, out[i]["feedback_id"], "invalid_date", "reject", "not-a-date")
        rejected.add(i)
    for i in take(rng, pool, 2):
        channel = out[i]["channel"]                           # in_store -> in-store, online -> Online
        out[i]["channel"] = channel.replace("_", "-") if "_" in channel else channel.capitalize()
        issues.add(src, out[i]["feedback_id"], "code_format", "fix", out[i]["channel"])
    dup_rows = []
    for i in take(rng, pool, 3):
        dup_rows.append(dict(out[i]))
        issues.add(src, out[i]["feedback_id"], "duplicate", "reject", "second copy of the row")

    loaded_ratings = [r for n, r in enumerate(ratings) if n not in rejected]
    out += dup_rows
    rng.shuffle(out)
    raw, rej = len(out), len(rejected) + len(dup_rows)
    return out, {"raw_rows": raw, "expected_rejected": rej, "expected_loaded": raw - rej,
                 "expected_avg_rating": round(sum(loaded_ratings) / len(loaded_ratings), 2)}


# ---------------------------------------------------------------------------
# inventory_db: staging.raw_inventory
# (source_record_id = snapshot_date|product_code|region_code)
# ---------------------------------------------------------------------------
def build_inventory(rng, loaded_sales, issues):
    """Weekly stock for the stocked products (P001-P004) in each region.

    stock_on_hand is the stock on snapshot_date (start of the week). Deliveries arrive at
    the start of the week; the stock covers every loaded sale, so it is never negative.
    """
    src = "inventory_db"
    weeks = DAYS // 7 + 1                                  # 13 weekly snapshots
    sold = defaultdict(int)
    for s in loaded_sales:
        sold[((s["date"] - START_DATE).days // 7, s["product_code"], s["region_code"])] += s["quantity"]

    clean = []
    for code, (_, _, _, cost, stocked, _) in PRODUCTS.items():
        if not stocked:
            continue
        for region in REGIONS:
            stock = START_STOCK
            for week in range(weeks):
                units = sold[(week, code, region)]
                received = 0
                while stock + received - units < REORDER_POINT:
                    received += REORDER_QTY
                clean.append({"snapshot_date": (START_DATE + timedelta(weeks=week)).isoformat(),
                              "product_code": code, "region_code": region,
                              "stock_on_hand": stock, "unit_cost": cost})
                stock = stock + received - units
                assert stock >= 0, f"negative stock: {code} {region} week {week}"
    clean.sort(key=lambda r: (r["snapshot_date"], r["product_code"], r["region_code"]))

    def rid(r):
        return f"{r['snapshot_date']}|{r['product_code']}|{r['region_code']}"

    out = [dict(r) for r in clean]
    pool, rejected = set(range(len(out))), 0
    for i in take(rng, pool, 1):
        out[i]["stock_on_hand"] = -clean[i]["stock_on_hand"]
        issues.add(src, rid(out[i]), "out_of_range", "reject", out[i]["stock_on_hand"])
        rejected += 1
    for i in take(rng, pool, 1):
        out[i]["unit_cost"] = None
        issues.add(src, rid(out[i]), "missing_value", "reject", "unit_cost")
        rejected += 1
    extra = [{"snapshot_date": out[0]["snapshot_date"], "product_code": "P005", "region_code": "GH-ACC",
              "stock_on_hand": 10, "unit_cost": 60.00}]           # a service has no stock
    issues.add(src, rid(extra[0]), "unknown_code", "reject", "P005 is not a stocked product")
    rejected += 1
    for i in take(rng, pool, 2):
        extra.append(dict(out[i]))
        issues.add(src, rid(out[i]), "duplicate", "reject", "second copy of the snapshot")
        rejected += 1

    out += extra
    raw = len(out)
    return out, {"raw_rows": raw, "expected_rejected": rejected, "expected_loaded": raw - rejected,
                 "stocked_products": [c for c, p in PRODUCTS.items() if p[4]]}


# ---------------------------------------------------------------------------
# Writers
# ---------------------------------------------------------------------------
def write_csv(path, rows, fieldnames=None):
    with path.open("w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=fieldnames or list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)
    print(f"Wrote {len(rows):>4} rows -> {path.relative_to(BASE_DIR)}")


def write_text(path, text, rows):
    path.write_text(text, encoding="utf-8", newline="\n")       # same bytes on every OS
    print(f"Wrote {rows:>4} rows -> {path.relative_to(BASE_DIR)}")


# ---------------------------------------------------------------------------
def main(seed=42):
    rng = random.Random(seed)
    issues = Issues()

    # 1. Build everything in memory
    customers = sorted(rng.sample(range(CUSTOMER_IDS[0], CUSTOMER_IDS[1] + 1), CUSTOMERS))
    pos_rows, pos_loaded, pos = build_pos_sales(rng, customers, issues)
    order_rows, order_loaded, orders = build_online_orders(rng, customers, issues)
    loaded_sales = pos_loaded + order_loaded
    feedback_rows, feedback = build_feedback(rng, loaded_sales, issues)
    inventory_rows, inventory = build_inventory(rng, loaded_sales, issues)

    sources = {"pos_csv": pos, "orders_api": orders, "inventory_db": inventory, "feedback_csv": feedback}
    for name, info in sources.items():
        info["expected_fixed"] = issues.count(name, "fix")
        assert info["expected_rejected"] == issues.count(name, "reject"), name
        assert info["expected_loaded"] == info["raw_rows"] - info["expected_rejected"], name

    # 2. Check the project requirements BEFORE writing anything
    assert len(loaded_sales) >= 500, "need 500+ valid sales"
    assert feedback["expected_loaded"] >= 200, "need 200+ valid feedback records"
    assert {s["product_code"] for s in loaded_sales} == set(PRODUCTS), "need all 5 products"
    assert {s["region_code"] for s in loaded_sales} == set(REGIONS), "need all 4 regions"
    assert min(s["date"] for s in loaded_sales) >= START_DATE
    assert max(s["date"] for s in loaded_sales) <= END_DATE

    manifest = {
        "generated_by": "data-generator/generator/sample_data.py",
        "contract": "InsightFlow Team 2 staging contract v1",
        "seed": seed,
        "currency": CURRENCY,
        "date_range": [START_DATE.isoformat(), END_DATE.isoformat()],
        "days": DAYS,
        "products": list(PRODUCTS),
        "regions": list(REGIONS),
        "reconciliation_rule": "raw_rows - expected_rejected = expected_loaded, per source",
        "sources": sources,
        "totals": {
            "expected_loaded_sales": len(loaded_sales),
            "expected_revenue": round(sum(s["quantity"] * s["unit_price"] for s in loaded_sales), 2),
            "expected_units": sum(s["quantity"] for s in loaded_sales),
            "expected_loaded_feedback": feedback["expected_loaded"],
            "expected_loaded_inventory": inventory["expected_loaded"],
        },
    }

    # 3. Write
    for folder in (FILES_DIR, REFERENCE_DIR, SQL_DIR, EXPECTED_DIR):
        folder.mkdir(exist_ok=True)
    write_csv(REFERENCE_DIR / "products.csv", [
        {"product_code": c, "product_name": p[0], "category": p[1], "unit_price": money(p[2]),
         "unit_cost": "" if p[3] is None else money(p[3]), "is_stocked": str(p[4]).lower()}
        for c, p in PRODUCTS.items()])
    write_csv(REFERENCE_DIR / "regions.csv", [
        {"region_code": c, "region_name": r[0], "country": r[1]} for c, r in REGIONS.items()])
    write_csv(FILES_DIR / "pos_sales.csv", pos_rows)
    write_csv(FILES_DIR / "feedback.csv", feedback_rows)
    write_text(FILES_DIR / "online_orders.json", json.dumps(order_rows, indent=2) + "\n", len(order_rows))

    cols = ["snapshot_date", "product_code", "region_code", "stock_on_hand", "unit_cost"]
    values = ",\n".join("(" + ", ".join(sql_literal(r[c]) for c in cols) + ")" for r in inventory_rows)
    write_text(SQL_DIR / "02-seed-inventory.sql",
               "-- GENERATED by sample_data.py - do not edit by hand.\n"
               "-- Source inventory_db: weekly stock snapshots, read by the inventory connector.\n"
               f"INSERT INTO inventory ({', '.join(cols)}) VALUES\n{values};\n", len(inventory_rows))

    (EXPECTED_DIR / "manifest.json").write_text(json.dumps(manifest, indent=2) + "\n",
                                                encoding="utf-8", newline="\n")
    write_csv(EXPECTED_DIR / "injected_issues.csv", issues.rows)

    print(f"\nLoaded sales: {len(loaded_sales)} | loaded feedback: {feedback['expected_loaded']} | "
          f"inventory rows: {inventory['expected_loaded']} | injected issues: {len(issues.rows)} | "
          f"seed: {seed}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Generate InsightFlow sample data (staging contract v1)")
    parser.add_argument("--seed", type=int, default=42)
    main(parser.parse_args().seed)