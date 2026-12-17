"""
InsightFlow - Automated report generation (Issue #32, Data Engineer B)

Builds one self-contained HTML report (charts embedded, opens in any browser,
can be emailed or printed to PDF) plus a JSON file with the same numbers.

Usage
    python report_generator.py                         # Prince's sample data (data-generator/)
    python report_generator.py --source warehouse      # read the warehouse
    python report_generator.py --source warehouse --start 2026-11-01 --end 2026-11-30
    python report_generator.py --region Rwanda-Kigali

From code (e.g. right after the ETL load step):
    from report_generator import generate_report
    result = generate_report(source="warehouse", run_id=run_id)
    result["html_path"], result["json_path"], result["summary"]

All numbers come from business_metrics.py - the report never calculates
anything on its own, so it always agrees with the API and METRICS.md.
"""
from __future__ import annotations

import argparse
import base64
import html
import io
import json
import os
from datetime import datetime
from typing import Optional

import matplotlib

matplotlib.use("Agg")  # no screen needed (Docker / CI)
import matplotlib.pyplot as plt  # noqa: E402
import matplotlib.ticker as mticker  # noqa: E402

import business_metrics as bm  # noqa: E402

BLUE = "#2a6fdb"
GREY = "#8a94a6"


# --------------------------------------------------------------------------
# Charts (Matplotlib -> PNG -> base64 so the HTML is one file)
# --------------------------------------------------------------------------
def _png(fig) -> str:
    buf = io.BytesIO()
    fig.savefig(buf, format="png", dpi=110, bbox_inches="tight")
    plt.close(fig)
    return base64.b64encode(buf.getvalue()).decode("ascii")


def _style(ax, title):
    ax.set_title(title, loc="left", fontsize=12, fontweight="bold")
    ax.spines[["top", "right"]].set_visible(False)
    ax.grid(axis="y", color="#e6e9ef", linewidth=0.8)
    ax.set_axisbelow(True)


def chart_daily_revenue(result) -> Optional[str]:
    if not result["labels"]:
        return None
    fig, ax = plt.subplots(figsize=(9, 3.2))
    x = range(len(result["labels"]))
    ax.plot(x, result["values"], color=BLUE, linewidth=1.8)
    ax.fill_between(x, result["values"], color=BLUE, alpha=0.08)
    step = max(1, len(x) // 8)
    ax.set_xticks(list(x)[::step])
    ax.set_xticklabels(result["labels"][::step], rotation=0, fontsize=8)
    ax.yaxis.set_major_formatter(mticker.StrMethodFormatter("${x:,.0f}"))
    _style(ax, "Daily revenue")
    return _png(fig)


def chart_bar(labels, values, title, money=False, horizontal=False) -> Optional[str]:
    pairs = [(l, v) for l, v in zip(labels, values) if v is not None]
    if not pairs:
        return None
    labels, values = zip(*pairs)
    fig, ax = plt.subplots(figsize=(6, 3.2))
    if horizontal:
        ax.barh(labels[::-1], values[::-1], color=BLUE)
        ax.grid(axis="x", color="#e6e9ef")
        if money:
            ax.xaxis.set_major_formatter(mticker.StrMethodFormatter("${x:,.0f}"))
    else:
        ax.bar(labels, values, color=BLUE)
        if money:
            ax.yaxis.set_major_formatter(mticker.StrMethodFormatter("${x:,.0f}"))
        ax.tick_params(axis="x", labelsize=8)
    _style(ax, title)
    if horizontal:
        ax.grid(axis="y", visible=False)
    return _png(fig)


# --------------------------------------------------------------------------
# HTML helpers
# --------------------------------------------------------------------------
def _money(v):
    return "—" if v is None else f"${v:,.2f}"


def _num(v, suffix=""):
    return "—" if v is None else f"{v:,}{suffix}"


def _img(b64, alt):
    if b64 is None:
        return f'<p class="empty">No data for {html.escape(alt)} in this period.</p>'
    return f'<img alt="{html.escape(alt)}" src="data:image/png;base64,{b64}">'


def _is_number(c) -> bool:
    s = str(c).strip()
    return isinstance(c, (int, float)) or (s[:1] in "$-—" or s[:1].isdigit())


def _table(headers, rows):
    # Numbers right-aligned, text (product / region names) left-aligned.
    numeric = [all(_is_number(r[i]) for r in rows) if rows else False for i in range(len(headers))]
    align = lambda i: "" if numeric[i] else " style='text-align:left'"  # noqa: E731
    head = "".join(f"<th{align(i)}>{html.escape(h)}</th>" for i, h in enumerate(headers))
    body = "".join(
        "<tr>" + "".join(f"<td{align(i)}>{html.escape(str(c))}</td>" for i, c in enumerate(r)) + "</tr>"
        for r in rows
    )
    return f"<table><thead><tr>{head}</tr></thead><tbody>{body}</tbody></table>"


CSS = """
body{font-family:Segoe UI,Helvetica,Arial,sans-serif;color:#1d2433;max-width:1000px;margin:32px auto;padding:0 20px}
h1{margin:0 0 4px;font-size:26px} h2{font-size:18px;margin:36px 0 10px;border-bottom:1px solid #e6e9ef;padding-bottom:6px}
.meta{color:#5b6478;font-size:13px}
.cards{display:grid;grid-template-columns:repeat(auto-fit,minmax(170px,1fr));gap:12px;margin-top:20px}
.card{border:1px solid #e6e9ef;border-radius:8px;padding:12px 14px}
.card .label{font-size:12px;color:#5b6478;text-transform:uppercase;letter-spacing:.03em}
.card .value{font-size:22px;font-weight:600;margin-top:4px}
img{max-width:100%} .row{display:grid;grid-template-columns:1fr 1fr;gap:20px;align-items:start}
table{border-collapse:collapse;width:100%;font-size:13px} th,td{padding:6px 8px;border-bottom:1px solid #eef0f4;text-align:right}
th:first-child,td:first-child{text-align:left} th{color:#5b6478;font-weight:600}
.empty{color:#8a94a6;font-style:italic} .note{font-size:12px;color:#5b6478}
@media print{body{margin:0}} @media(max-width:700px){.row{grid-template-columns:1fr}}
"""


# --------------------------------------------------------------------------
# Report
# --------------------------------------------------------------------------
def build_metrics(sales, feedback, inventory, start_date=None, end_date=None, region=None):
    """Run every metric once with the same filters."""
    f = dict(start_date=start_date, end_date=end_date)
    metrics = {
        "daily_revenue": bm.daily_revenue(sales, region=region, **f),
        "top_products": bm.top_products(sales, limit=5, region=region, **f),
        # feedback has no region in the warehouse, so satisfaction ignores the region filter
        "customer_satisfaction": bm.customer_satisfaction(feedback, **f) if feedback is not None else None,
        "inventory_turnover": bm.inventory_turnover(sales, inventory, region=region, **f)
        if inventory is not None else None,
        "regional_comparison": bm.regional_comparison(sales, feedback, inventory, **f),
    }
    return metrics


def render_html(metrics, title, period_text, source, generated_at, run_id=None, region=None):
    rev, top = metrics["daily_revenue"], metrics["top_products"]
    sat, inv, reg = (metrics["customer_satisfaction"], metrics["inventory_turnover"],
                     metrics["regional_comparison"])

    cards = [
        ("Total revenue", _money(rev["summary"]["total_revenue"])),
        ("Avg daily revenue", _money(rev["summary"]["average_daily_revenue"])),
        ("Top product", top["labels"][0] if top["labels"] else "—"),
        ("Avg rating (1-5)", _num(sat["summary"]["average_rating"]) if sat else "—"),
        ("CSAT", _num(sat["summary"]["csat_percent"], " %") if sat else "—"),
        ("Inventory turnover", _num(inv["summary"]["overall_turnover"], "×") if inv else "—"),
        ("Top region", reg["summary"]["top_region_by_revenue"] or "—"),
    ]
    cards_html = "".join(
        f'<div class="card"><div class="label">{html.escape(l)}</div>'
        f'<div class="value">{html.escape(str(v))}</div></div>' for l, v in cards
    )

    meta = f"Period: {html.escape(period_text)} · Source: {html.escape(source)}"
    if region:
        meta += f" · Region: {html.escape(region)}"
    if run_id:
        meta += f" · ETL run: {html.escape(str(run_id))}"
    meta += f" · Generated {html.escape(generated_at)}"

    parts = [
        f"<!DOCTYPE html><html lang='en'><head><meta charset='utf-8'>"
        f"<meta name='viewport' content='width=device-width,initial-scale=1'>"
        f"<title>{html.escape(title)}</title><style>{CSS}</style></head><body>",
        f"<h1>{html.escape(title)}</h1><div class='meta'>{meta}</div>",
        f"<div class='cards'>{cards_html}</div>",
        "<h2>1. Daily revenue</h2>", _img(chart_daily_revenue(rev), "daily revenue"),
        "<h2>2. Top 5 products</h2><div class='row'>",
        _img(chart_bar(top["labels"], top["values"], "Revenue by product", money=True, horizontal=True),
             "top products"),
        _table(["#", "Product", "Revenue", "Units"],
               [(r["rank"], r["product"], _money(r["revenue"]), f"{r['units_sold']:,}") for r in top["rows"]]),
        "</div>",
    ]

    parts.append("<h2>3. Customer satisfaction</h2>")
    if sat:
        parts += ["<div class='row'>",
                  _img(chart_bar(sat["labels"], sat["values"], "Average rating by product"), "satisfaction"),
                  _table(["Product", "Avg rating", "CSAT %", "Responses"],
                         [(r["product"], r["average_rating"], r["csat_percent"], r["responses"])
                          for r in sat["rows"]]),
                  "</div>"]
        if region:
            parts.append("<p class='note'>Feedback has no region, so satisfaction covers all regions.</p>")
    else:
        parts.append("<p class='empty'>No feedback data available.</p>")

    parts.append("<h2>4. Inventory turnover</h2>")
    if inv:
        parts += ["<div class='row'>",
                  _img(chart_bar(inv["labels"], inv["values"], "Turnover by product (×)"), "turnover"),
                  _table(["Product", "Units sold", "Avg stock", "Turnover"],
                         [(r["product"], f"{r['units_sold']:,}", f"{r['average_stock']:,.1f}", _num(r["turnover"], "×"))
                          for r in inv["rows"]]),
                  "</div><p class='note'>Turnover = units sold ÷ average stock on hand. "
                  "Products without stock (Service Pro) are excluded.</p>"]
    else:
        parts.append("<p class='empty'>No inventory data available.</p>")

    parts += [
        "<h2>5. Regional comparison</h2><div class='row'>",
        _img(chart_bar(reg["labels"], reg["values"], "Revenue by region", money=True), "regions"),
        _table(["Region", "Revenue", "Share", "Orders", "Avg order", "Turnover"],
               [(r["region"], _money(r["revenue"]), f"{r['revenue_share_percent']} %", r["orders"],
                 _money(r["average_order_value"]), _num(r.get("inventory_turnover"), "×"))
                for r in reg["rows"]]),
        "</div>",
        "<p class='note' style='margin-top:32px'>Metric definitions: data-engineering/METRICS.md</p>",
        "</body></html>",
    ]
    return "".join(parts)


def generate_report(source="generator", start_date=None, end_date=None, region=None,
                    output_dir="reports", run_id=None, data=None, engine=None) -> dict:
    """Generate the HTML + JSON report and return their paths and the summary.

    source: "generator" (Prince's data-generator/ files, cleaned by sample_loader),
            "warehouse", or "csv" (old starter sample_sales.csv / sample_feedback.csv).
    data:   optional (sales, feedback, inventory) tuple - skips loading (used by tests).
    """
    if data is not None:
        sales, feedback, inventory = data
    elif source == "warehouse":
        sales, feedback, inventory = bm.load_from_warehouse(engine)
    elif source == "generator":
        from sample_loader import load_from_generator
        sales, feedback, inventory = load_from_generator()
    elif source == "csv":
        sales, feedback, inventory = bm.load_from_csv()
    else:
        raise ValueError("source must be 'generator', 'warehouse' or 'csv'")

    metrics = build_metrics(sales, feedback, inventory, start_date, end_date, region)
    labels = metrics["daily_revenue"]["labels"]
    period_text = f"{labels[0]} to {labels[-1]}" if labels else "no data"
    now = datetime.now()
    generated_at = now.strftime("%Y-%m-%d %H:%M")

    os.makedirs(output_dir, exist_ok=True)
    stem = f"insightflow_report_{now.strftime('%Y%m%d_%H%M%S')}"
    html_path = os.path.join(output_dir, stem + ".html")
    json_path = os.path.join(output_dir, stem + ".json")

    with open(html_path, "w", encoding="utf-8") as fh:
        fh.write(render_html(metrics, "InsightFlow Business Report", period_text, source,
                             generated_at, run_id, region))

    summary = {name: (m["summary"] if m else None) for name, m in metrics.items()}
    payload = {"generated_at": now.isoformat(timespec="seconds"), "source": source,
               "run_id": None if run_id is None else str(run_id), "period": period_text,
               "filters": {"start_date": start_date, "end_date": end_date, "region": region},
               "summary": summary, "metrics": metrics}
    with open(json_path, "w", encoding="utf-8") as fh:
        json.dump(payload, fh, indent=2, default=str)

    return {"html_path": html_path, "json_path": json_path, "summary": summary}


def main():
    p = argparse.ArgumentParser(description="Generate the InsightFlow business report.")
    p.add_argument("--source", choices=["generator", "warehouse", "csv"], default="generator")
    p.add_argument("--start", dest="start_date")
    p.add_argument("--end", dest="end_date")
    p.add_argument("--region")
    p.add_argument("--output-dir", default="reports")
    args = p.parse_args()
    result = generate_report(args.source, args.start_date, args.end_date, args.region, args.output_dir)
    print(f"Report: {result['html_path']}\nData:   {result['json_path']}")


if __name__ == "__main__":
    main()
