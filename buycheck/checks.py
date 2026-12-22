"""The nine checks. Each one is a SQL query that finds suspect rows, plus the fix it suggests.

A finding never edits the export. It carries the changes that would fix it, so impact.py can test them.
`certain` is False when only the customer can say whether the data is wrong; those become questions.
"""
from dataclasses import dataclass, field

from .data import rows


@dataclass
class Finding:
    check: str
    item_id: str
    branch: str
    detail: str
    changes: list
    certain: bool = True
    question: str = ""
    items: tuple = ()          # items whose orders the fix can move
    excess: float = 0          # dollars the raw data over-buys (filled in by impact.py)
    shortfall: float = 0       # dollars the raw data under-buys
    orders: list = field(default_factory=list)

    def __post_init__(self):
        self.items = self.items or (self.item_id,)

    @property
    def impact(self):
        return self.excess + self.shortfall


def duplicate_lines(con):
    """The same order line exported twice, usually by a join that fans out."""
    sql = """
        SELECT * FROM sales
        QUALIFY row_number() OVER (PARTITION BY order_id, line_no, item_id, branch ORDER BY row_id) > 1
    """
    return [
        Finding("Duplicate sales line", r["item_id"], r["branch"],
                f"Order {r['order_id']} line {r['line_no']} ({r['qty']:g} units) appears more than once.",
                [("sales", r["row_id"], "excluded", True)])
        for r in rows(con, sql)
    ]


def not_a_sale(con):
    """Write-offs, samples and stock corrections booked as sales: units left, but nobody was charged.

    A missing customer is not enough. In the real wholesaler file 1 line in 4 has no customer and is a normal sale.
    """
    sql = "SELECT * FROM sales WHERE qty > 0 AND coalesce(unit_price, 0) <= 0"
    return [
        Finding("Not a real sale", r["item_id"], r["branch"],
                f"Order {r['order_id']} has {r['qty']:g} units with no price.",
                [("sales", r["row_id"], "excluded", True)])
        for r in rows(con, sql)
    ]


def cancelled_sale(con):
    """A sale fully reversed within 30 days by the same customer. The demand never existed."""
    sql = """
        SELECT sale.*, back.order_id AS back_id, back.order_date - sale.order_date AS days
        FROM sales sale
        JOIN sales back
          ON back.item_id = sale.item_id AND back.branch = sale.branch
         AND back.customer_id = sale.customer_id AND back.qty = -sale.qty
         AND back.order_date BETWEEN sale.order_date AND sale.order_date + 30
        WHERE sale.qty > 0
        QUALIFY row_number() OVER (PARTITION BY back.row_id ORDER BY days, sale.row_id) = 1
            AND row_number() OVER (PARTITION BY sale.row_id ORDER BY days, back.row_id) = 1
    """
    return [
        Finding("Cancelled sale", r["item_id"], r["branch"],
                f"Order {r['order_id']} ({r['qty']:g} units) was fully reversed {r['days']} days later "
                f"by {r['back_id']}.",
                [("sales", r["row_id"], "excluded", True)])
        for r in rows(con, sql)
    ]


def one_off_order(con):
    """One order far above the item's normal line, by a customer who never ordered that much before."""
    sql = """
        WITH typical AS (
            SELECT item_id, branch, median(qty) AS usual, count(*) AS lines
            FROM sales WHERE qty > 0 GROUP BY ALL
        )
        SELECT s.*, t.usual FROM sales s JOIN typical t USING (item_id, branch)
        WHERE t.lines >= 8 AND s.qty >= 10 * t.usual
          AND NOT EXISTS (
              SELECT 1 FROM sales other
              WHERE other.item_id = s.item_id AND other.customer_id = s.customer_id
                AND other.order_id <> s.order_id AND other.qty >= s.qty / 2)
    """
    return [
        Finding("One-off large order", r["item_id"], r["branch"],
                f"Order {r['order_id']} is {r['qty']:g} units. The usual line is {r['usual']:g}.",
                [("sales", r["row_id"], "excluded", True)], certain=False,
                question=f"Was order {r['order_id']} ({r['qty']:g} units of {r['item_id']}) a one-time job, "
                         f"or will customer {r['customer_id']} buy that much again?")
        for r in rows(con, sql)
    ]


def dead_purchase_order(con):
    """An open purchase order 90+ days overdue. The system thinks stock is coming, so it does not reorder."""
    sql = """
        SELECT p.*, (SELECT max(order_date) FROM sales) - p.due_date AS late
        FROM po_lines p
        WHERE p.received_date IS NULL AND p.qty_ordered > coalesce(p.qty_received, 0) AND late >= 90
    """
    return [
        Finding("Purchase order never closed", r["item_id"], r["branch"],
                f"PO {r['po_id']} still shows {r['qty_ordered'] - (r['qty_received'] or 0):g} units on order, "
                f"{r['late']} days overdue.",
                [("po_lines", r["row_id"], "qty_ordered", r["qty_received"] or 0)], certain=False,
                question=f"Is PO {r['po_id']} for {r['item_id']} still coming, or should it be closed?")
        for r in rows(con, sql)
    ]


def case_or_each(con):
    """An open PO entered in cases while stock is counted in eaches. The price per line gives it away."""
    sql = """
        SELECT p.*, i.unit_cost AS item_cost, round(p.unit_cost / i.unit_cost) AS per_case
        FROM po_lines p JOIN items i USING (item_id)
        WHERE p.received_date IS NULL AND i.unit_cost > 0
          AND per_case >= 4 AND abs(p.unit_cost / i.unit_cost - per_case) <= 0.05 * per_case
    """
    return [
        Finding("Cases counted as single units", r["item_id"], r["branch"],
                f"PO {r['po_id']} costs ${r['unit_cost']:,.2f} a unit against ${r['item_cost']:,.2f} on the item, "
                f"so {r['qty_ordered']:g} looks like cases of {r['per_case']:g}.",
                [("po_lines", r["row_id"], "qty_ordered", r["qty_ordered"] * r["per_case"])])
        for r in rows(con, sql)
    ]


def stale_lead_time(con):
    """The lead time on the item is far from what the last five receipts took."""
    sql = """
        WITH recent AS (
            SELECT item_id, received_date - order_date AS days FROM po_lines
            WHERE received_date IS NOT NULL
            QUALIFY row_number() OVER (PARTITION BY item_id ORDER BY received_date DESC) <= 5
        )
        SELECT i.item_id, i.lead_time_days AS listed, median(days)::INTEGER AS actual, count(*) AS receipts
        FROM recent JOIN items i USING (item_id)
        GROUP BY ALL
        HAVING receipts >= 3 AND abs(actual - listed) >= 10
           AND greatest(actual, listed) >= 1.5 * least(actual, listed)
    """
    return [
        Finding("Lead time out of date", r["item_id"], "all",
                f"The item says {r['listed']} days. The last {r['receipts']} deliveries took about {r['actual']}.",
                [("items", r["item_id"], "lead_time_days", r["actual"])])
        for r in rows(con, sql)
    ]


def replaced_item(con):
    """An item was replaced, but its sales history stayed on the old number."""
    sql = """
        SELECT old.item_id, old.replaced_by, s.row_id
        FROM items old JOIN items new ON new.item_id = old.replaced_by
        JOIN sales s ON s.item_id = old.item_id
        WHERE old.status <> 'active' AND new.status = 'active'
        ORDER BY s.row_id
    """
    moves = {}
    for r in rows(con, sql):
        moves.setdefault((r["item_id"], r["replaced_by"]), []).append(r["row_id"])
    return [
        Finding("Replaced item lost its history", new, "all",
                f"{old} was replaced by {new}, but {len(ids):,} sales lines are still on {old}.",
                [("sales", row_id, "item_id", new) for row_id in ids], items=(old, new))
        for (old, new), ids in moves.items()
    ]


def negative_stock(con):
    """Stock below zero is a counting or timing error, and it inflates the next order."""
    return [
        Finding("Stock below zero", r["item_id"], r["branch"],
                f"On hand is {r['on_hand']:g} units.",
                [("stock", r["row_id"], "on_hand", 0)], certain=False,
                question=f"Can someone count {r['item_id']} at {r['branch']}? The system says {r['on_hand']:g}.")
        for r in rows(con, "SELECT * FROM stock WHERE on_hand < 0")
    ]


CHECKS = [
    duplicate_lines, not_a_sale, cancelled_sale, one_off_order, dead_purchase_order,
    case_or_each, stale_lead_time, replaced_item, negative_stock,
]


def run_checks(con):
    """Run every check. A row already removed by an earlier check is not reported a second time."""
    findings, removed = [], set()
    for check in CHECKS:
        for finding in check(con):
            exclusions = {change[1] for change in finding.changes if change[2] == "excluded"}
            if exclusions and exclusions <= removed:
                continue
            removed |= exclusions
            findings.append(finding)
    return findings
