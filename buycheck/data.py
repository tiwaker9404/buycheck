"""Load the four CSV files of an export into DuckDB, and hand rows to the planner."""
from collections import defaultdict
from pathlib import Path

import duckdb

SCHEMA = {
    "items": {
        "item_id": "VARCHAR", "description": "VARCHAR", "supplier": "VARCHAR", "unit_cost": "DOUBLE",
        "pack_qty": "INTEGER", "lead_time_days": "INTEGER", "status": "VARCHAR", "replaced_by": "VARCHAR",
    },
    "stock": {"item_id": "VARCHAR", "branch": "VARCHAR", "on_hand": "DOUBLE"},
    "sales": {
        "order_id": "VARCHAR", "line_no": "INTEGER", "order_date": "DATE", "customer_id": "VARCHAR",
        "item_id": "VARCHAR", "branch": "VARCHAR", "qty": "DOUBLE", "unit_price": "DOUBLE",
    },
    "po_lines": {
        "po_id": "VARCHAR", "item_id": "VARCHAR", "branch": "VARCHAR", "order_date": "DATE", "due_date": "DATE",
        "received_date": "DATE", "qty_ordered": "DOUBLE", "qty_received": "DOUBLE", "unit_cost": "DOUBLE",
    },
}


def connect(folder):
    """Open an in-memory database holding the export. Every row gets a row_id so a fix can name it."""
    con = duckdb.connect()
    for table, columns in SCHEMA.items():
        path = Path(folder) / f"{table}.csv"
        if not path.exists():
            raise SystemExit(f"Missing file: {path}")
        spec = ", ".join(f"'{name}': '{kind}'" for name, kind in columns.items())
        con.execute(
            f"CREATE TABLE {table} AS SELECT row_number() OVER () AS row_id, * "
            f"FROM read_csv(?, header = true, columns = {{{spec}}})",
            [str(path)],
        )
    return con


class Export:
    """The export as plain rows, grouped by item, so one item can be re-planned without touching the rest."""

    def __init__(self, con):
        self.items = {row["item_id"]: row for row in rows(con, "SELECT * FROM items")}
        self.by_item = {
            table: _group(rows(con, f"SELECT * FROM {table}")) for table in ("stock", "sales", "po_lines")
        }
        self.as_of = con.execute("SELECT max(order_date) FROM sales").fetchone()[0]


def rows(con, sql, params=None):
    result = con.execute(sql, params or [])
    names = [column[0] for column in result.description]
    return [dict(zip(names, row)) for row in result.fetchall()]


def _group(table_rows):
    grouped = defaultdict(list)
    for row in table_rows:
        grouped[row["item_id"]].append(row)
    return grouped
