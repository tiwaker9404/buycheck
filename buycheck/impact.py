"""Price each finding: fix it alone, plan again, and see how far the orders move."""
from .plan import plan_items


def price_findings(export, findings):
    for finding in findings:
        before = plan_items(export, finding.items)
        after = plan_items(export, finding.items, finding.changes)
        finding.excess = finding.shortfall = 0
        finding.orders = []
        for key in sorted(before.keys() | after.keys()):
            was = before.get(key, {"units": 0, "dollars": 0})
            now = after.get(key, {"units": 0, "dollars": 0})
            gap = was["dollars"] - now["dollars"]
            finding.excess += max(gap, 0)
            finding.shortfall += max(-gap, 0)
            if gap:
                finding.orders.append({"item_id": key[0], "branch": key[1], "was": was["units"], "now": now["units"]})
    return sorted(findings, key=lambda f: -f.impact)


def order_gap(plan_a, plan_b):
    """Total dollars by which two plans differ, line by line."""
    zero = {"dollars": 0}
    return sum(
        abs(plan_a.get(key, zero)["dollars"] - plan_b.get(key, zero)["dollars"])
        for key in plan_a.keys() | plan_b.keys()
    )


def all_changes(findings):
    return [change for finding in findings for change in finding.changes]
