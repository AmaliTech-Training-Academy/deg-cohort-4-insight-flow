"""
Load Prince's generated sample data (data-generator/) as CLEAN DataFrames for
business_metrics.py - so metrics, reports and QA checks can run on the team's
shared dataset before the full ETL pipeline is running.

    from sample_loader import load_from_generator
    sales, feedback, inventory = load_from_generator()           # clean data
    sales, feedback, inventory, rejected = load_from_generator(return_rejected=True)

The real pipeline (validate_run -> clean_* -> warehouse) stays the source of
truth. This loader applies the SAME documented rules (data-generator/README.md,
"Data quality rules") and is checked against Prince's answer keys
(expected/manifest.json and expected/injected_issues.csv) in
tests/test_sample_loader.py. If the two ever disagree, the pipeline wins.

Output columns (same as the warehouse loader):
    sales:     date, product, region, country, channel, quantity, unit_price, source_record_id
    feedback:  date, product, channel, rating, source_record_id
    inventory: date, product, region, country, stock_quantity, unit_cost
"""
from __future__ import annotations

import csv
import json
import os
import re
from datetime import date, datetime

import pandas as pd

DEFAULT_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "data-generator")
DATE_MIN, DATE_MAX = date(2026, 9, 15), date(2026, 12, 13)
CUSTOMER_MIN, CUSTOMER_MAX = 1000, 9999
CHANNELS = {"in_store", "online"}


class _Reject(Exception):
    def __init__(self, rule, detail=""):
        super().__init__(rule)
        self.rule, self.detail = rule, detail


# --------------------------------------------------------------------------
# Field checks - each returns the clean value or raises _Reject(rule)
# --------------------------------------------------------------------------
def _date(value):
    """ISO date; dd/mm/yyyy is fixed to ISO (rule date_format, action fix)."""
    text = "" if value is None else str(value).strip()
    if not text:
        raise _Reject("missing_value", "date")
    for fmt, fixed in (("%Y-%m-%d", False), ("%d/%m/%Y", True)):
        try:
            d = datetime.strptime(text, fmt).date()
            break
        except ValueError:
            continue
    else:
        raise _Reject("invalid_date", text)
    if not DATE_MIN <= d <= DATE_MAX:
        raise _Reject("date_out_of_range", text)
    return d, fixed


def _code(value, allowed, field):
    """Trim + upper case (rule code_format, action fix); must exist in reference."""
    if value is None or str(value).strip() == "":
        raise _Reject("missing_value", field)
    code = str(value).strip().upper()
    if code not in allowed:
        raise _Reject("unknown_code", code)
    return code, code != value


def _int(value, field, low=None, high=None):
    if value is None or str(value).strip() == "":
        raise _Reject("missing_value", field)
    try:
        number = int(str(value).strip())
    except ValueError:
        raise _Reject("invalid_number", f"{field}={value}")
    if (low is not None and number < low) or (high is not None and number > high):
        raise _Reject("out_of_range", f"{field}={number}")
    return number


def _money(value, field):
    if value is None or str(value).strip() == "":
        raise _Reject("missing_value", field)
    try:
        amount = float(str(value).strip())
    except ValueError:
        raise _Reject("invalid_number", f"{field}={value}")
    if amount < 0:
        raise _Reject("out_of_range", f"{field}={amount}")
    return round(amount, 2)


# --------------------------------------------------------------------------
# Readers
# --------------------------------------------------------------------------
def _read_csv(path):
    with open(path, newline="", encoding="utf-8") as fh:
        return list(csv.DictReader(fh))


_INSERT_ROW = re.compile(r"\('([^']*)',\s*'([^']*)',\s*'([^']*)',\s*(-?\d+|NULL),\s*(-?[\d.]+|NULL)\)")


def _read_inventory_sql(path):
    """Rows of the generated INSERT statement in source_db/02-seed-inventory.sql."""
    rows = []
    with open(path, encoding="utf-8") as fh:
        for m in _INSERT_ROW.finditer(fh.read()):
            d, p, r, stock, cost = m.groups()
            rows.append({"snapshot_date": d, "product_code": p, "region_code": r,
                         "stock_on_hand": None if stock == "NULL" else stock,
                         "unit_cost": None if cost == "NULL" else cost})
    return rows


def _process(source, rows, record_id, clean_row, rejected, fixed_ids):
    """Shared loop: duplicate check first (first copy wins), then the field rules."""
    seen, out = set(), []
    for raw in rows:
        rid = record_id(raw)
        if rid in seen:
            rejected.append({"source_name": source, "source_record_id": rid, "rule": "duplicate"})
            continue
        seen.add(rid)
        try:
            row, fixed = clean_row(raw)
        except _Reject as e:
            rejected.append({"source_name": source, "source_record_id": rid, "rule": e.rule,
                             "detail": e.detail})
            continue
        row["source_record_id"] = rid
        if fixed:
            fixed_ids.append((source, rid))
        out.append(row)
    return out


# --------------------------------------------------------------------------
# Public
# --------------------------------------------------------------------------
def load_from_generator(data_dir: str = DEFAULT_DIR, return_rejected: bool = False):
    ref = os.path.join(data_dir, "reference")
    products = {r["product_code"]: r for r in _read_csv(os.path.join(ref, "products.csv"))}
    regions = {r["region_code"]: r for r in _read_csv(os.path.join(ref, "regions.csv"))}
    stocked = {c for c, r in products.items() if r["is_stocked"].strip().lower() == "true"}
    rejected, fixed = [], []

    def sale(raw, date_key, channel):
        d, f1 = _date(raw.get(date_key))
        p, f2 = _code(raw.get("product_code"), products, "product_code")
        r, f3 = _code(raw.get("region_code"), regions, "region_code")
        _int(raw.get("customer_id"), "customer_id", CUSTOMER_MIN, CUSTOMER_MAX)
        q = _int(raw.get("quantity"), "quantity", low=1)
        price = _money(raw.get("unit_price"), "unit_price")
        return ({"date": d, "product": products[p]["product_name"], "region": regions[r]["region_name"],
                 "country": regions[r]["country"], "channel": channel, "quantity": q,
                 "unit_price": price}, f1 or f2 or f3)

    files = os.path.join(data_dir, "files")
    pos = _process("pos_csv", _read_csv(os.path.join(files, "pos_sales.csv")),
                   lambda r: r["sale_id"], lambda r: sale(r, "sale_date", "in_store"), rejected, fixed)
    with open(os.path.join(files, "online_orders.json"), encoding="utf-8") as fh:
        orders = [o for o in json.load(fh) if o.get("order_status", "completed") == "completed"]
    online = _process("orders_api", orders, lambda r: r["order_id"],
                      lambda r: sale(r, "order_date", "online"), rejected, fixed)

    def fb(raw):
        d, f1 = _date(raw.get("feedback_date"))
        p, f2 = _code(raw.get("product_code"), products, "product_code")
        _int(raw.get("customer_id"), "customer_id", CUSTOMER_MIN, CUSTOMER_MAX)
        rating = _int(raw.get("rating"), "rating", 1, 5)
        channel = str(raw.get("channel") or "").strip().lower().replace("-", "_")
        if channel not in CHANNELS:
            raise _Reject("code_format", raw.get("channel"))
        return ({"date": d, "product": products[p]["product_name"], "channel": channel,
                 "rating": rating}, f1 or f2 or channel != raw.get("channel"))

    feedback = _process("feedback_csv", _read_csv(os.path.join(files, "feedback.csv")),
                        lambda r: r["feedback_id"], fb, rejected, fixed)

    def inv(raw):
        d, f1 = _date(raw["snapshot_date"])
        p, f2 = _code(raw["product_code"], products, "product_code")
        if p not in stocked:
            raise _Reject("unknown_code", f"{p} is not a stocked product")
        r, f3 = _code(raw["region_code"], regions, "region_code")
        stock = _int(raw["stock_on_hand"], "stock_on_hand", low=0)
        cost = _money(raw["unit_cost"], "unit_cost")
        return ({"date": d, "product": products[p]["product_name"], "region": regions[r]["region_name"],
                 "country": regions[r]["country"], "stock_quantity": stock, "unit_cost": cost},
                f1 or f2 or f3)

    inventory = _process(
        "inventory_db", _read_inventory_sql(os.path.join(data_dir, "source_db", "02-seed-inventory.sql")),
        lambda r: f'{r["snapshot_date"]}|{r["product_code"]}|{r["region_code"]}', inv, rejected, fixed)

    result = (pd.DataFrame(pos + online), pd.DataFrame(feedback), pd.DataFrame(inventory))
    if return_rejected:
        return result + (pd.DataFrame(rejected),)
    return result
