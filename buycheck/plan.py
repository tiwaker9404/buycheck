"""A deliberately simple reorder calculation.

It is not a forecasting model. It is a fixed ruler: run it on the data as exported, run it again with one
problem fixed, and the difference is what that problem costs.

    target  = daily demand x (lead time + review period + safety days)
    order   = target - on hand - on order, rounded up to full packs
"""
import math
from datetime import timedelta

DEMAND_DAYS = 180
REVIEW_DAYS = 30
SAFETY_DAYS = 14


def plan_items(export, item_ids, changes=()):
    """Return {(item_id, branch): order} for these items, after applying the given changes.

    A change is (table, row_id, column, new value). Items are changed with their item_id as the row_id.
    """
    edits = {}
    for table, row_id, column, value in changes:
        edits.setdefault((table, row_id), {})[column] = value

    def current(table):
        for item_id in item_ids:
            for row in export.by_item[table].get(item_id, ()):
                yield {**row, **edits.get((table, row["row_id"]), {})}

    window_start = export.as_of - timedelta(days=DEMAND_DAYS)
    demand, on_order, on_hand = {}, {}, {}
    for row in current("stock"):
        on_hand[row["item_id"], row["branch"]] = row["on_hand"]
    for row in current("sales"):
        # Returns are not negative demand: a return today says nothing about today's demand.
        if row["order_date"] > window_start and row["qty"] > 0 and not row.get("excluded"):
            key = row["item_id"], row["branch"]
            demand[key] = demand.get(key, 0) + row["qty"]
    for row in current("po_lines"):
        if row["received_date"] is None:
            key = row["item_id"], row["branch"]
            on_order[key] = on_order.get(key, 0) + max(0, row["qty_ordered"] - (row["qty_received"] or 0))

    orders = {}
    for key in set(on_hand) | set(demand):
        item = export.items.get(key[0])
        if item is None:
            continue
        item = {**item, **edits.get(("items", key[0]), {})}
        daily = demand.get(key, 0) / DEMAND_DAYS
        target = daily * (item["lead_time_days"] + REVIEW_DAYS + SAFETY_DAYS)
        need = target - on_hand.get(key, 0) - on_order.get(key, 0)
        pack = max(1, item["pack_qty"] or 1)
        stocked = item["status"] == "active"
        units = math.ceil(round(need / pack, 6)) * pack if need > 0 and stocked else 0
        orders[key] = {"units": units, "dollars": units * item["unit_cost"]}
    return orders
