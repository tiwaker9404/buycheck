"""Does cleaning the history help on real orders? A blind test on a real UK wholesaler's two-year sales file.

    python bench/real_wholesaler.py online_retail_II.xlsx

Data: Online Retail II, Daqing Chen, UCI Machine Learning Repository, CC BY 4.0, https://doi.org/10.24432/C5CG6D

For each cutoff month we hide everything after it, forecast the next 90 days from the last 180, once from the
raw history and once after the checks, and compare both with what customers then bought and kept.
The file has no stock, purchase orders, costs or lead times, so only the sales checks run, and money is sales
value in pounds, not purchase cost.
"""
import sys
import tempfile
from collections import defaultdict
from concurrent.futures import ProcessPoolExecutor
from datetime import timedelta
from pathlib import Path

import pandas as pd

from buycheck.checks import cancelled_sale, not_a_sale, one_off_order
from buycheck.data import SCHEMA, Export, connect
from buycheck.plan import DEMAND_DAYS

HORIZON = 90
CUTOFFS = pd.date_range("2010-06-30", "2011-08-31", freq="ME")


def load(path):
    cache = Path(path).with_suffix(".csv")
    if not cache.exists():
        pd.concat(pd.read_excel(path, sheet_name=None), names=["sheet"]).reset_index(level=0).to_csv(cache, index=False)
    raw = pd.read_csv(cache, dtype={"Invoice": str, "StockCode": str})
    raw["InvoiceDate"] = pd.to_datetime(raw["InvoiceDate"])
    # The two sheets overlap: 1-9 December 2010 is in both. Keep the second sheet's copy.
    first, second = raw["sheet"].unique()
    overlap = (raw["sheet"] == first) & raw["Invoice"].isin(set(raw.loc[raw["sheet"] == second, "Invoice"]))
    print(f"{len(raw):,} rows; {overlap.sum():,} are in both sheets and counted once")
    raw = raw[~overlap]
    raw = raw[raw["StockCode"].str.match(r"^\d{5}")]  # drops postage, bank charges, manual adjustments
    return pd.DataFrame({
        "order_id": raw["Invoice"], "line_no": raw.groupby("Invoice").cumcount() + 1,
        "order_date": raw["InvoiceDate"].dt.date, "customer_id": raw["Customer ID"].astype("Int64").astype(str).replace("<NA>", ""),
        "item_id": raw["StockCode"].str.upper(), "branch": "UK", "qty": raw["Quantity"], "unit_price": raw["Price"],
    })


def write_export(sales, folder):
    price = sales[sales["unit_price"] > 0].groupby("item_id")["unit_price"].median()
    items = pd.DataFrame({"item_id": sales["item_id"].unique()})
    items["unit_cost"] = items["item_id"].map(price).fillna(0)
    items = items.assign(description="", supplier="", pack_qty=1, lead_time_days=30, status="active", replaced_by="")
    Path(folder).mkdir(parents=True, exist_ok=True)
    items[list(SCHEMA["items"])].to_csv(f"{folder}/items.csv", index=False)
    sales.to_csv(f"{folder}/sales.csv", index=False)
    for table in ("stock", "po_lines"):
        pd.DataFrame(columns=list(SCHEMA[table])).to_csv(f"{folder}/{table}.csv", index=False)


def kept_sales(sales, folder):
    """What customers bought, paid for and did not send straight back, over the whole file."""
    write_export(sales, folder)
    con = connect(folder)
    bad = {f.changes[0][1] for f in not_a_sale(con) + cancelled_sale(con)}
    frame = sales.reset_index(drop=True)
    return frame[(frame["qty"] > 0) & ~(frame.index + 1).isin(bad)]


CHECKS = {"not a sale": [not_a_sale], "cancelled": [cancelled_sale], "one-off": [one_off_order]}
CHECKS["all"] = [check for checks in CHECKS.values() for check in checks]


def score(job):
    """Forecast error in pounds at one cutoff, per check: raw, cleaned, and an even trim as a control.

    The control removes the same number of units, but spread evenly over the flagged items. If it did as well
    as the checks, the gain would only come from forecasting less, not from finding the right lines.
    """
    cutoff, folder, actual = job
    con = connect(folder)
    export = Export(con)
    start = cutoff - timedelta(days=DEMAND_DAYS)
    window = {s["row_id"]: s for group in export.by_item["sales"].values() for s in group
              if s["order_date"] > start and s["qty"] > 0}
    units = defaultdict(float)
    for line in window.values():
        units[line["item_id"]] += line["qty"]
    flagged = {check: {f.changes[0][1] for f in check(con)} & window.keys() for check in CHECKS["all"]}
    result = {}
    for name, checks in CHECKS.items():
        cut = defaultdict(float)
        for row_id in set().union(*(flagged[check] for check in checks)):
            cut[window[row_id]["item_id"]] += window[row_id]["qty"]
        share = sum(cut.values()) / sum(units[item] for item in cut)
        totals = [0.0, 0.0, 0.0]
        for item, removed in cut.items():
            for i, forecast in enumerate((units[item], units[item] - removed, units[item] * (1 - share))):
                gap = forecast * HORIZON / DEMAND_DAYS - actual.get(item, 0)
                totals[i] += abs(gap) * export.items[item]["unit_cost"]
        result[name] = (len(cut), *totals)
    return cutoff, result


def main(path):
    sales = load(path)
    with tempfile.TemporaryDirectory() as work:
        kept = kept_sales(sales, work + "/all")
        jobs = []
        for cutoff in CUTOFFS.date:
            write_export(sales[sales["order_date"] <= cutoff], f"{work}/{cutoff}")
            after = kept[(kept["order_date"] > cutoff) & (kept["order_date"] <= cutoff + timedelta(days=HORIZON))]
            jobs.append((cutoff, f"{work}/{cutoff}", after.groupby("item_id")["qty"].sum().to_dict()))
        with ProcessPoolExecutor() as pool:
            results = list(pool.map(score, jobs))
    print(f"\n{'history up to':<14}{'items':>7}{'raw error':>12}{'cleaned':>12}{'change':>8}{'even trim':>12}{'change':>8}")
    for cutoff, result in results:
        line(str(cutoff), *result["all"])
    print(f"\n{'check':<14}{'items':>7}{'raw error':>12}{'cleaned':>12}{'change':>8}{'even trim':>12}{'change':>8}")
    for name in CHECKS:
        line(name, *(sum(result[name][i] for _, result in results) for i in range(4)))
        better = sum(result[name][2] < result[name][1] for _, result in results)
        print(f"{'':<14}cleaned beats raw in {better} of {len(results)} months")


def line(name, items, raw, clean, trim):
    print(f"{name:<14}{items:>7,}{raw:>12,.0f}{clean:>12,.0f}{clean / raw - 1:>8.1%}{trim:>12,.0f}{trim / raw - 1:>8.1%}")


if __name__ == "__main__":
    main(sys.argv[1])
