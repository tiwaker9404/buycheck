"""Make up a small distributor, then break its data in known ways.

Nothing here is real. It exists because a real export has no answer key: here we know every fault that was
planted, so we can count what the checks catch, miss, and flag by mistake.
"""
import csv
import json
import random
from datetime import date, timedelta
from pathlib import Path

from .data import SCHEMA

AS_OF = date(2026, 11, 30)
HISTORY_DAYS = 540
BRANCHES = ["Oakland", "Reno", "Fresno"]
PRODUCTS = ["Ball valve", "Copper elbow", "Run capacitor", "Contactor", "Air filter", "PVC coupling", "Thermostat",
            "Condensate pump", "Flare nut", "Pressure switch", "Hose bibb", "Pipe hanger"]
FAULTS_EACH = 6


def make(seed=1, items=300):
    """Return (clean tables, broken tables, answer key)."""
    rng = random.Random(seed)
    clean = {table: [] for table in SCHEMA}
    customers = [f"C{n:03d}" for n in range(1, 121)]
    order_no = 10_000
    for n in range(items):
        cost = round(rng.lognormvariate(2.7, 1.0), 2) + 0.5
        lead = rng.choice([7, 14, 21, 30, 45])
        item = {
            "item_id": f"SKU-{n + 1:04d}", "description": f"{rng.choice(PRODUCTS)} {rng.choice(['A', 'B', 'C'])}{n + 1}",
            "supplier": f"Supplier {rng.randrange(1, 26)}", "unit_cost": round(cost, 2),
            "pack_qty": rng.choice([1, 1, 6, 10, 12]), "lead_time_days": lead,
            "status": "active", "replaced_by": None,
        }
        clean["items"].append(item)
        regulars = rng.sample(customers, 12)
        big_buyer = rng.choice(regulars) if rng.random() < 0.15 else None  # large but normal: must not be flagged
        for branch in BRANCHES:
            gap = rng.choice([4, 7, 12, 25])
            usual = rng.choice([2, 4, 8, 15])
            day = AS_OF - timedelta(days=HISTORY_DAYS) + timedelta(days=rng.randrange(gap))
            while day <= AS_OF:
                order_no += 1
                customer = rng.choice(regulars)
                qty = max(1, round(usual * rng.lognormvariate(0, 0.5)))
                if customer == big_buyer:
                    qty = usual * rng.randint(8, 14)
                line = {
                    "order_id": f"SO{order_no}", "line_no": 1, "order_date": day, "customer_id": customer,
                    "item_id": item["item_id"], "branch": branch, "qty": qty, "unit_price": round(cost * 1.35, 2),
                }
                clean["sales"].append(line)
                if rng.random() < 0.01 and qty > 2:  # ordinary partial return: must not be flagged
                    clean["sales"].append({**line, "order_id": f"RT{order_no}", "qty": -(qty // 2),
                                           "order_date": min(AS_OF, day + timedelta(days=9))})
                day += timedelta(days=max(1, round(rng.expovariate(1 / gap))))
            recent = sum(s["qty"] for s in clean["sales"][-400:] if s["item_id"] == item["item_id"]
                         and s["branch"] == branch and s["qty"] > 0 and s["order_date"] > AS_OF - timedelta(days=180))
            daily = recent / 180
            clean["stock"].append({"item_id": item["item_id"], "branch": branch,
                                   "on_hand": round(daily * rng.uniform(0, 70))})
            for k in range(4):  # past deliveries, each a little early or late
                ordered = AS_OF - timedelta(days=100 + 90 * k + rng.randrange(20))
                took = max(2, round(lead * rng.uniform(0.85, 1.2)))
                clean["po_lines"].append(_po(clean, item, branch, ordered, lead, max(1, round(daily * 60)), took))
            if rng.random() < 0.5:  # an open order, sometimes genuinely a few weeks late: must not be flagged
                ordered = AS_OF - timedelta(days=rng.randrange(lead + 40))
                clean["po_lines"].append(_po(clean, item, branch, ordered, lead, max(1, round(daily * 30)), None))
    broken, key = _break(clean, rng)
    return clean, broken, key


def _po(tables, item, branch, ordered, lead, qty, took):
    # Supplier prices drift, so a PO cost is rarely equal to the item cost.
    cost = item["unit_cost"] * (1 + 0.1 * ((len(tables["po_lines"]) % 5) - 2) / 2)
    return {
        "po_id": f"PO{len(tables['po_lines']) + 1:05d}", "item_id": item["item_id"], "branch": branch,
        "order_date": ordered, "due_date": ordered + timedelta(days=lead),
        "received_date": ordered + timedelta(days=took) if took else None,
        "qty_ordered": qty, "qty_received": qty if took else 0, "unit_cost": round(cost, 2),
    }


def _break(clean, rng):
    """Plant each fault on its own item. Edits `clean` only where the truth itself needs a new row."""
    broken = {table: [dict(row) for row in rows] for table, rows in clean.items()}
    items = [row["item_id"] for row in clean["items"]]
    rng.shuffle(items)
    key = []

    def pick():
        return items.pop(), rng.choice(BRANCHES)

    def lines(item_id, branch):
        return [s for s in broken["sales"] if s["item_id"] == item_id and s["branch"] == branch
                and s["qty"] > 0 and s["order_date"] > AS_OF - timedelta(days=170)]

    def note(check, item_id, branch):
        key.append({"check": check, "item_id": item_id, "branch": branch})

    def fake_sale(item_id, branch, **changes):
        source = rng.choice(lines(item_id, branch))
        row = {**source, "order_id": f"SO{90_000 + len(key)}", **changes}
        broken["sales"].append(row)
        return row

    for _ in range(FAULTS_EACH):
        item_id, branch = pick()
        for source in rng.sample(lines(item_id, branch), min(3, len(lines(item_id, branch)))):
            broken["sales"].append(dict(source))
        note("Duplicate sales line", item_id, branch)

        item_id, branch = pick()
        fake_sale(item_id, branch, qty=rng.randint(20, 300), unit_price=0)
        note("Not a real sale", item_id, branch)

        item_id, branch = pick()
        sale = fake_sale(item_id, branch, qty=rng.randint(50, 500),
                         order_date=AS_OF - timedelta(days=rng.randrange(30, 160)))
        broken["sales"].append({**sale, "order_id": sale["order_id"].replace("SO", "RT"), "qty": -sale["qty"],
                                "order_date": sale["order_date"] + timedelta(days=rng.randrange(15))})
        note("Cancelled sale", item_id, branch)

        item_id, branch = pick()
        fake_sale(item_id, branch, qty=rng.randint(300, 900), customer_id=f"C{900 + len(key)}")
        note("One-off large order", item_id, branch)

        item_id, branch = pick()
        item = next(i for i in clean["items"] if i["item_id"] == item_id)
        ordered = AS_OF - timedelta(days=item["lead_time_days"] + rng.randrange(95, 300))
        broken["po_lines"].append(_po(broken, item, branch, ordered, item["lead_time_days"], rng.randint(50, 400), None))
        note("Purchase order never closed", item_id, branch)

        item_id, branch = pick()
        item = next(i for i in clean["items"] if i["item_id"] == item_id)
        case, cases = rng.choice([6, 10, 12, 24]), rng.randint(5, 25)
        po = _po(broken, item, branch, AS_OF - timedelta(days=5), item["lead_time_days"], cases * case, None)
        clean["po_lines"].append(dict(po))
        broken["po_lines"].append({**po, "qty_ordered": cases, "unit_cost": round(item["unit_cost"] * case, 2)})
        note("Cases counted as single units", item_id, branch)

        item_id, _ = pick()
        item = next(i for i in broken["items"] if i["item_id"] == item_id)
        slower = item["lead_time_days"] < 30
        item["lead_time_days"] = item["lead_time_days"] * 3 if slower else item["lead_time_days"] // 3
        note("Lead time out of date", item_id, "all")

        new_id, _ = pick()
        old_id = new_id + "-OLD"
        source = next(i for i in clean["items"] if i["item_id"] == new_id)
        retired = {**source, "item_id": old_id, "status": "discontinued", "replaced_by": new_id}
        clean["items"].append(dict(retired))
        broken["items"].append(dict(retired))
        for row in broken["sales"]:
            if row["item_id"] == new_id and row["order_date"] < AS_OF - timedelta(days=40):
                row["item_id"] = old_id
        note("Replaced item lost its history", new_id, "all")

        item_id, branch = pick()
        stock = next(s for s in broken["stock"] if s["item_id"] == item_id and s["branch"] == branch)
        truth = next(s for s in clean["stock"] if s["item_id"] == item_id and s["branch"] == branch)
        truth["on_hand"] = 0
        stock["on_hand"] = -rng.randint(10, 200)
        note("Stock below zero", item_id, branch)
    return broken, key


def write(tables, folder):
    folder = Path(folder)
    folder.mkdir(parents=True, exist_ok=True)
    for table, columns in SCHEMA.items():
        with open(folder / f"{table}.csv", "w", newline="") as handle:
            writer = csv.DictWriter(handle, columns)
            writer.writeheader()
            writer.writerows(tables[table])


def write_sample(folder, seed=1):
    clean, broken, key = make(seed)
    write(broken, folder)
    Path(folder, "answer_key.json").write_text(json.dumps(key, indent=1))
    return clean, broken, key
