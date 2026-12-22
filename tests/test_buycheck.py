from datetime import date

import pytest

from buycheck.checks import run_checks
from buycheck.data import SCHEMA, Export, connect
from buycheck.impact import price_findings
from buycheck.plan import plan_items
from buycheck.sample import write

ITEM = {"item_id": "A", "description": "Valve", "supplier": "S", "unit_cost": 10, "pack_qty": 1,
        "lead_time_days": 16, "status": "active", "replaced_by": None}


def sale(n, qty=6, day=date(2026, 6, 30), **changes):
    return {"order_id": f"SO{n}", "line_no": 1, "order_date": day, "customer_id": "C1", "item_id": "A",
            "branch": "X", "qty": qty, "unit_price": 15, **changes}


def po(**changes):
    return {"po_id": "P1", "item_id": "A", "branch": "X", "order_date": date(2026, 6, 1), "due_date": date(2026, 7, 1),
            "received_date": None, "qty_ordered": 10, "qty_received": 0, "unit_cost": 10, **changes}


@pytest.fixture
def check(tmp_path):
    def run(sales=None, items=(ITEM,), stock=0, pos=()):
        tables = {table: [] for table in SCHEMA}
        tables["items"] = list(items)
        # 30 lines of 6 over 180 days is one a day, so the target is 16 + 30 + 14 = 60 units.
        tables["sales"] = [sale(n) for n in range(30)] + list(sales or [])
        tables["stock"] = [{"item_id": "A", "branch": "X", "on_hand": stock}]
        tables["po_lines"] = list(pos)
        write(tables, tmp_path)
        con = connect(tmp_path)
        export = Export(con)
        return export, price_findings(export, run_checks(con))
    return run


def test_plan_arithmetic(check):
    export, findings = check(stock=5, pos=[po()])
    assert plan_items(export, ["A"])["A", "X"] == {"units": 45, "dollars": 450}
    assert findings == []


def test_order_rounds_up_to_full_packs(check):
    export, _ = check(items=[{**ITEM, "pack_qty": 25}])
    assert plan_items(export, ["A"])["A", "X"]["units"] == 75


def test_cancelled_sale_is_priced(check):
    _, [found] = check([sale(98, 180), sale(99, -180)])
    # 180 extra units is one more a day: 60 more units ordered, at $10.
    assert (found.check, found.excess, found.shortfall) == ("Cancelled sale", 600, 0)


def test_return_after_30_days_is_a_normal_return(check):
    _, findings = check([sale(98, 9, date(2026, 5, 1)), sale(99, -9)])
    assert findings == []


def test_partial_return_is_not_a_cancellation(check):
    _, findings = check([sale(98, 9), sale(99, -4)])
    assert findings == []


def test_one_off_order_becomes_a_question(check):
    _, [found] = check([sale(99, 180, customer_id="NEW")])
    assert found.check == "One-off large order" and not found.certain and "SO99" in found.question


def test_customer_who_often_buys_big_is_left_alone(check):
    _, findings = check([sale(98, 180), sale(99, 150)])
    assert findings == []


def test_free_line_is_reported_once_even_if_it_is_also_large(check):
    _, findings = check([sale(99, 180, customer_id="NEW", unit_price=0)])
    assert [f.check for f in findings] == ["Not a real sale"]


def test_missing_customer_alone_is_a_normal_sale(check):
    _, findings = check([sale(99, customer_id=None)])
    assert findings == []


def test_duplicate_line(check):
    _, [found] = check([sale(0)])
    assert (found.check, found.excess) == ("Duplicate sales line", 20)


def test_dead_purchase_order_hides_a_shortage(check):
    _, [found] = check(pos=[po(due_date=date(2026, 4, 1), qty_ordered=50, qty_received=20)])
    # 30 units will never come. The plan orders 30 but needs 60.
    assert (found.check, found.shortfall, found.excess) == ("Purchase order never closed", 300, 0)


def test_slightly_late_purchase_order_is_left_alone(check):
    _, findings = check(pos=[po(due_date=date(2026, 4, 2))])
    assert findings == []


def test_cases_counted_as_units(check):
    _, [found] = check(pos=[po(qty_ordered=4, unit_cost=121)])
    # 4 cases of 12 is 48 units on the way, not 4.
    assert (found.check, found.excess) == ("Cases counted as single units", 440)


def test_supplier_price_rise_is_not_a_case(check):
    _, findings = check(pos=[po(unit_cost=14)])
    assert findings == []


def test_stale_lead_time(check):
    late = [po(po_id=f"P{n}", order_date=date(2026, 1, 1), received_date=date(2026, 2, 16), qty_received=10)
            for n in range(3)]
    _, [found] = check(pos=late)
    # Deliveries take 46 days, not 16: 30 more days of demand.
    assert (found.check, found.shortfall) == ("Lead time out of date", 300)


def test_replaced_item_gets_its_history_back(check):
    old = {**ITEM, "status": "discontinued", "replaced_by": "B"}
    _, [found] = check(items=[old, {**ITEM, "item_id": "B"}])
    assert (found.check, found.item_id, found.shortfall) == ("Replaced item lost its history", "B", 600)


def test_negative_stock(check):
    _, [found] = check(stock=-7)
    assert (found.check, found.excess, found.certain) == ("Stock below zero", 70, False)
