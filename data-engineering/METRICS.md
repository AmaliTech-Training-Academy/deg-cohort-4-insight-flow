# InsightFlow — Business Metric Definitions

Owner: Olivier Kwizera (Data Engineer B, Analytics & Reporting). Issues #29–#33.
Code: `data-engineering/business_metrics.py` · Tests: `data-engineering/tests/test_business_metrics.py`

These definitions are the source of truth. QA can recompute every metric independently from them.
If a formula changes, update this file in the same pull request.

## Shared rules

| Rule | Definition |
|---|---|
| Revenue of a sale | `quantity × unit_price`, always recalculated. Any stored `total` column is not used. |
| Valid sale | `quantity` and `unit_price` are numeric and `quantity > 0`. Other rows are excluded. |
| Valid rating | A whole number from 1 to 5. Other values are excluded. |
| Date filter | `start_date` and `end_date` are both **inclusive**. Without them, all data is used. |
| Region filter | Exact match on the region name, e.g. `Rwanda-Kigali`. |
| Rounding | Money is rounded to 2 decimals, ratings to 2, percentages to 1. Rounding happens **after** summing. |
| Revenue shares | Rounded with the largest-remainder method so the regions **always add up to exactly 100.0 %**. A single share can therefore differ by 0.1 from plain rounding, so compare individual shares with a tolerance of ±0.1. |
| Country | `Ghana` or `Rwanda`. From `dim_region.country` in the warehouse; for CSV data it is taken from the region name (`Ghana-Accra` → `Ghana`). The `country` filter works wherever `region` does. |
| Region filter scope | Applies to daily revenue, top products and inventory turnover. **Not** to satisfaction (feedback has no region; the response then shows `"region": null`). Regional comparison always shows all regions. |
| Default date range | Without `start_date`/`end_date`, daily revenue runs from the first to the last day **that has sales**. To be sure to get all 90 days, pass both dates. |

## 1. Daily revenue
`daily_revenue(date) = Σ quantity × unit_price` over all valid sales on that date.

- Days in the range with no sales appear with revenue **0**.
- Summary: `total_revenue` is the sum over the range. `average_daily_revenue` is `total_revenue` divided by the number of days in the range, **including zero days**.

## 2. Top 5 products
Products are ranked by **total revenue** (default) or by **units sold** (`by=units`).

- `revenue(product) = Σ quantity × unit_price`, `units_sold(product) = Σ quantity`
- Tie-break: first the other measure (descending), then product name A→Z.
- Returns the top `limit` products (default 5).

## 3. Customer satisfaction
Computed from valid ratings only:

- `average_rating = mean(rating)`, on a scale of 1–5
- `csat_percent = (number of ratings ≥ 4) / (number of ratings) × 100`
- Returned overall and per product. Returns `null` when there are no ratings.

## 4. Inventory turnover (unit based)
`turnover = units sold in period / average stock on hand in period`

- Average stock is the mean of the stock snapshots (`stock_quantity`) in the period. When no region filter is applied, stock is first summed across regions for each date.
- Only **stocked products** count. A product with no inventory snapshots at all (Service Pro, `is_stocked = false`) is left out of turnover, both per product and overall.
- If a stocked product's average stock is 0, its turnover is `null`.
- Source: `fact_inventory.stock_on_hand` (weekly or daily snapshots per product × region).

## 5. Regional comparison
One row per region (sorted by revenue, highest first):

| Field | Formula |
|---|---|
| `revenue` | Σ quantity × unit_price |
| `units_sold` | Σ quantity |
| `orders` | number of valid sales rows |
| `average_order_value` | revenue / orders |
| `revenue_share_percent` | region revenue / total revenue of all regions × 100 |
| `average_rating`, `csat_percent` | as in metric 3, **only if feedback data has a region** |
| `inventory_turnover` | as in metric 4, only if inventory data is available |

> `fact_feedback` has no region (the source data has none), so satisfaction is not part of the regional comparison.

### By country and by month (US-11)
- `level=country` groups the same fields by country instead of region (Ghana vs Rwanda). Shares again add up to exactly 100.0.
- `monthly`: revenue per calendar month (`YYYY-MM`) per region or country = Σ quantity × unit_price for that month. Months with no sales show 0.

## Testing on Prince's shared dataset (before the pipeline runs)
`sample_loader.load_from_generator()` reads `data-generator/` (POS CSV, orders JSON, feedback CSV, inventory SQL seed),
applies the data quality rules from `data-generator/README.md` and returns clean data in the same shape as the warehouse.
`tests/test_sample_loader.py` checks it against Prince's answer keys: the same 35 rejected rows (same rules) and the
manifest totals (514 sales, 61,250.50 USD, 1,286 units, 214 feedback with average 3.88, 206 inventory snapshots).

```python
from sample_loader import load_from_generator
import business_metrics as bm
sales, feedback, inventory = load_from_generator()
bm.daily_revenue(sales, start_date="2026-09-15", end_date="2026-12-13")
```

## Where the data comes from (warehouse)
| Metric input | Warehouse source |
|---|---|
| Sales | `fact_sales` joined to `dim_date`, `dim_product`, `dim_region`, `dim_channel` |
| Feedback | `fact_feedback` joined to `dim_date`, `dim_product`, `dim_channel` |
| Inventory | `fact_inventory` joined to `dim_date`, `dim_product`, `dim_region` |

Connection: the `WAREHOUSE_DATABASE_URL` environment variable (same as the Alembic setup).
Run against the warehouse with: `python business_metrics.py warehouse`.

## Worked example (from the unit tests)
| date | product | region | qty | price | revenue |
|---|---|---|---|---|---|
| 2026-12-01 | Widget A | Rwanda-Kigali | 2 | 10 | 20 |
| 2026-12-01 | Widget B | Rwanda-Huye | 1 | 50 | 50 |
| 2026-12-03 | Widget A | Rwanda-Kigali | 3 | 10 | 30 |
| 2026-12-03 | Gadget X | Ghana-Accra | 10 | 1 | 10 |
| 2026-12-03 | Gadget X | Ghana-Accra | −1 | 1 | excluded |

- Daily revenue: 12-01 → 70, 12-02 → 0, 12-03 → 40. Total 110, average 36.67.
- Top products by revenue: Widget A (50, 5 units), Widget B (50, 1 unit), Gadget X (10).
- Kigali revenue share: 50 / 110 = 45.5 %. Average order value is 50 / 2 = 25.
- Ratings 5, 4, 2, 3 (a 9 is excluded): average 3.5, CSAT 50 %.
