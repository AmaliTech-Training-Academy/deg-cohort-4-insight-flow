# InsightFlow — Reporting API Contract (metrics endpoints)

Proposed by Olivier Kwizera (DE B). Data comes from `business_metrics.py`. Each endpoint calls one function and returns its dict unchanged.
**Status:** this is an agreed format. The endpoints still need to be wired into the backend (framework to be confirmed with the PO).

All endpoints: `GET`, `Authorization: Bearer <JWT>`, response is JSON, base path `/api/metrics`.

## Endpoints

| Endpoint | Query parameters (all optional) | Function |
|---|---|---|
| `/api/metrics/daily-revenue` | `start_date`, `end_date`, `region` | `daily_revenue` |
| `/api/metrics/top-products` | `start_date`, `end_date`, `region`, `limit` (default 5), `by` = `revenue`\|`units` | `top_products` |
| `/api/metrics/satisfaction` | `start_date`, `end_date`, `region`, `product` | `customer_satisfaction` |
| `/api/metrics/inventory-turnover` | `start_date`, `end_date`, `region` | `inventory_turnover` |
| `/api/metrics/regional-comparison` | `start_date`, `end_date` | `regional_comparison` |

Dates use the `YYYY-MM-DD` format. Regions use the exact names in the data, e.g. `Rwanda-Kigali`.

## Response shape (identical for every endpoint)

```json
{
  "metric":  "top_products",
  "filters": { "start_date": "2026-11-01", "end_date": "2026-11-30", "region": null, "limit": 2, "by": "revenue" },
  "labels":  ["Widget B", "Gadget X"],
  "values":  [116583.86, 112648.59],
  "rows": [
    { "rank": 1, "product": "Widget B", "revenue": 116583.86, "units_sold": 1002 },
    { "rank": 2, "product": "Gadget X", "revenue": 112648.59, "units_sold": 1085 }
  ],
  "summary": { "products_ranked": 2, "ranked_by": "revenue" }
}
```

- `labels` + `values` → pass directly to Chart.js: `data: { labels, datasets: [{ label: "...", data: values }] }`
- `summary` → metric cards
- `rows` → tables and tooltips

### Fields per endpoint
| Endpoint | labels | values | rows fields | summary fields |
|---|---|---|---|---|
| daily-revenue | dates | revenue | date, revenue | total_revenue, average_daily_revenue, days |
| top-products | product names | revenue or units | rank, product, revenue, units_sold | products_ranked, ranked_by |
| satisfaction | product names | average rating | product, average_rating, csat_percent, responses | average_rating, csat_percent, responses |
| inventory-turnover | stocked product names (no Service Pro) | turnover (may be `null`) | product, units_sold, average_stock, turnover | overall_turnover, units_sold, average_stock |
| regional-comparison | region names | revenue | region, revenue, units_sold, orders, average_order_value, revenue_share_percent (+ average_rating, csat_percent, inventory_turnover when available) | regions, top_region_by_revenue, total_revenue |

## Errors
- `400` — bad parameter (e.g. `by=profit`, invalid date): `{ "error": "message" }`
- `401` — missing or invalid token
- Empty data returns `200` with empty `labels`/`values` and `null` summary values. Show an empty state; this is not an error.
