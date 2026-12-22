# buycheck: which data problem costs the most?

Purchasing software for distributors is only as good as the ERP export behind it. A typical export has far more
problems than anyone has time to fix. buycheck finds them and sorts them by one number: **how many dollars of
purchase orders change when that problem is fixed.**

```
export (4 CSV files) ─► 9 SQL checks ─► fix one problem, plan again, compare ─► ranked list + questions for the customer
```

## Quick start

```bash
pip install -e ".[dev]"
buycheck sample my_export          # a made-up distributor with planted problems
buycheck check my_export -o out    # writes out/report.html and out/findings.csv
python -m pytest -q
```

To use your own data, write `items.csv`, `stock.csv`, `sales.csv` and `po_lines.csv` with the columns listed in
`buycheck/data.py`.

## How it works

1. **Check.** Nine queries in `checks.py`: duplicate lines, free lines booked as sales, cancelled sales, one-off large
   orders, purchase orders never closed, cases counted as single units, stale lead times, replaced items that lost
   their history, and stock below zero.
2. **Price.** Each finding carries the change that would fix it. `impact.py` applies that one change, recalculates the
   orders for the items it touches, and records the difference. The export itself is never edited.
3. **Ask.** One-off orders, old purchase orders and negative stock can only be settled by the customer, so each one
   comes with a question to send.

The reorder formula in `plan.py` is simple on purpose: 180-day average demand x (lead time + 30 review days + 14 safety
days), minus stock on hand and on order, rounded up to full packs. It is a ruler for comparing problems, not a forecast
to buy from.

## Results on real orders

`bench/real_wholesaler.py` uses [Online Retail II](https://doi.org/10.24432/C5CG6D) (Daqing Chen, UCI Machine Learning
Repository, CC BY 4.0): two years of orders from a UK wholesaler, about a million lines. At 15 month-ends it hides the
future, forecasts the next 90 days with and without the sales checks, and compares both with what customers then bought
and kept.

| Check | Forecast error on flagged items | Same units removed evenly (control) | Months better than raw |
|---|---|---|---|
| Not a real sale | -11.8% | -7.5% | 15 of 15 |
| Cancelled sale | -4.8% | -3.9% | 14 of 15 |
| One-off large order | -18.3% | -11.0% | 13 of 15 |
| All three | **-17.6%** | **-10.9%** | 13 of 15 |

Read the control column. Raw history over-forecasts in this file, so removing *any* demand helps. About 11 of the 18
points come from that, and about 7 from removing the right lines. For cancelled sales alone the gap is only 1 point.
In the last two months, before the Christmas season, cleaning made the forecast slightly worse.

Two things the real file changed:

- I had planned to flag sales with no customer. Almost a quarter of the lines have none, so that check would have been
  wrong, and it was dropped.
- The file's two sheets overlap for nine days (22,523 rows). Loading both without checking counts those sales twice.

## Results on made-up data

`bench/planted_faults.py` plants 54 problems in each of 20 invented distributors (seeds 100-119).

| | |
|---|---|
| Planted problems found | 1,080 of 1,080 |
| False alarms | 397, moving $11,598 of orders in total |
| Wrong buying in the raw exports | $1,947,811 |
| Left after fixing everything | $23,006 |
| Left after fixing only the 10 costliest per company | $588,656 |
| Left after fixing 10 per company in item order | $1,683,622 |

The first row shows that the code does what it is meant to do. It says nothing about real exports, because the same
person wrote the problems and the checks. The useful rows are the last two: ten fixes in the right order remove 70% of
the wrong buying, and ten in item order remove 14%.

## Limits

- Only three of the nine checks have met real data. No public file has purchase orders, stock and lead times.
- It has not been connected to a live ERP. It reads CSV files.
- A cancelled sale and an ordinary full return look the same. Most false alarms are this, and they are small.
- Each problem is priced on its own, so the prices do not add up exactly when two hit the same item.
- Thresholds (10x the usual line, 90 days overdue, 1.5x lead time) are starting guesses to tune per customer.
- Seasonality is ignored.

## Licence

MIT.
