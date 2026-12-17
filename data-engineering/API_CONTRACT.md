# InsightFlow — Reporting API Contract (metrics endpoints)

Proposed by Olivier Kwizera (DE B). Data comes from `business_metrics.py`. Each endpoint calls one function and returns its dict unchanged.
**Status:** this is an agreed format. The endpoints still need to be wired into the backend (framework to be confirmed with the PO).

All endpoints: `GET`, `Authorization: Bearer <JWT>`, response is JSON, base path `/api/metrics`.

## Endpoints

| Endpoint | Query parameters (all optional) | Function |
|---|---|---|
| `/api/metrics/daily-revenue` | `start_date`, `end_date`, `region`, `country` | `daily_revenue` |
| `/api/metrics/top-products` | `start_date`, `end_date`, `region`, `country`, `limit` (default 5), `by` = `revenue`\|`units` | `top_products` |
| `/api/metrics/satisfaction` | `start_date`, `end_date`, `product` | `customer_satisfaction` |
| `/api/metrics/inventory-turnover` | `start_date`, `end_date`, `region`, `country` | `inventory_turnover` |
| `/api/metrics/regional-comparison` | `start_date`, `end_date`, `level` = `region` (default)\|`country` | `regional_comparison` |

- Dates: `YYYY-MM-DD`, both inclusive.
- `region`: one of `Ghana-Accra`, `Ghana-Kumasi`, `Rwanda-Kigali`, `Rwanda-Huye`.
- `country`: `Ghana` or `Rwanda` (from `dim_region.country`).
- Satisfaction has no region/country filter: feedback has no region. Any region/country sent is ignored and the response shows `null` for them.

## Response shape (identical for every endpoint)

```json
{
  "metric":  "top_products",
  "filters": { "start_date": "2026-11-01", "end_date": "2026-11-30", "region": null, "country": null, "limit": 2, "by": "revenue" },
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
| regional-comparison (`level=region`) | region names | revenue | region, country, revenue, units_sold, orders, average_order_value, revenue_share_percent (+ inventory_turnover) | regions, top_region_by_revenue, total_revenue |
| regional-comparison (`level=country`) | country names | revenue | country, revenue, units_sold, orders, average_order_value, revenue_share_percent (+ inventory_turnover) | countries, top_country_by_revenue, total_revenue |

`revenue_share_percent` values always add up to exactly 100.0.

### Monthly breakdown (regional-comparison only, US-11)
regional-comparison also returns `monthly`: revenue per calendar month for each region or country, for a **grouped bar chart**. Months with no sales are `0`.

`GET /api/metrics/regional-comparison?level=country`
```json
"monthly": {
  "labels": ["2026-10", "2026-11"],
  "series": [
    { "name": "Ghana",  "values": [306222.54, 313108.18] },
    { "name": "Rwanda", "values": [284307.62, 229031.55] }
  ]
}
```
Chart.js: `data: { labels: monthly.labels, datasets: monthly.series.map(s => ({ label: s.name, data: s.values })) }` with `type: "bar"`.

## Errors
- `400` — bad parameter (e.g. `by=profit`, `level=city`, invalid date): `{ "detail": "message" }` (same key as the rest of the API)
- `401` — missing or invalid token: `{ "detail": "..." }`
- Empty data returns `200` with empty `labels`/`values` and `null` summary values. Show an empty state; this is not an error.
