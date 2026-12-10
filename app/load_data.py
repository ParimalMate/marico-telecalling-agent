"""Step 1 - Load the Marico Excel workbook into a SQLite database.

Run from the project folder:
    .venv/bin/python -m app.load_data

What it does:
  1. Reads each data sheet from the Excel file.
  2. Cleans the values (trims text, turns dates into YYYY-MM-DD, Yes/No into 1/0).
  3. Creates one database table per sheet and inserts the rows.
  4. Runs data-quality checks and prints what it found.

The six reference tables are rebuilt each time, so the Excel file stays the
single source of truth for them. Tables the agent writes to (orders,
callbacks, do-not-call requests...) are never deleted - see app/store.py.
"""
import datetime
import sqlite3
from pathlib import Path

from openpyxl import load_workbook

from app.config import DB_PATH, EXCEL_PATH
from app.store import ensure_operational_tables

# Excel sheet name -> (database table name, primary key columns)
SHEETS = {
    "Retailer_Master": ("retailers", ["retailer_id"]),
    "Product_Master": ("products", ["sku_id"]),
    "Purchase_History": ("purchase_history", ["transaction_id"]),
    "Distributor_Inventory": ("inventory", ["distributor_id", "sku_id"]),
    "Retailer_Preferences": ("retailer_preferences", ["retailer_id"]),
    "Call_Scenarios": ("call_scenarios", ["scenario_id"]),
}

# Columns holding Yes/No that we store as 1/0 so code can test them directly.
YES_NO_COLUMNS = {"do_not_call_flag"}

# Counts the workbook's README sheet claims, used to flag discrepancies.
README_STATED_COUNTS = {
    "retailers": 100,
    "products": 20,
    "purchase_history": 1000,
    "inventory": 100,
    "retailer_preferences": 100,
    "call_scenarios": 20,
}


# ---------- reading & cleaning ----------

def clean_value(value):
    if isinstance(value, datetime.datetime):
        return value.date().isoformat()
    if isinstance(value, datetime.date):
        return value.isoformat()
    if isinstance(value, str):
        return value.strip()
    if isinstance(value, float) and value.is_integer():
        return int(value)
    return value


def read_sheet(workbook, sheet_name):
    """Return (column_names, list_of_row_dicts) for one sheet."""
    rows = workbook[sheet_name].iter_rows(values_only=True)
    columns = [str(h).strip().lower() for h in next(rows)]
    records = []
    for row in rows:
        if all(v is None for v in row):  # skip blank lines
            continue
        record = {col: clean_value(v) for col, v in zip(columns, row)}
        for col in YES_NO_COLUMNS & record.keys():
            flag = str(record[col]).lower()
            if flag not in ("yes", "no"):
                raise ValueError(f"{sheet_name}.{col}: expected Yes/No, got {record[col]!r}")
            record[col] = 1 if flag == "yes" else 0
        records.append(record)
    return columns, records


def sql_type(values):
    present = [v for v in values if v is not None]
    if present and all(isinstance(v, int) for v in present):
        return "INTEGER"
    if present and all(isinstance(v, (int, float)) for v in present):
        return "REAL"
    return "TEXT"


# ---------- writing ----------

def create_and_fill(conn, table, primary_key, columns, records):
    col_defs = ", ".join(f"{c} {sql_type([r[c] for r in records])}" for c in columns)
    conn.execute(f"CREATE TABLE {table} ({col_defs}, PRIMARY KEY ({', '.join(primary_key)}))")
    placeholders = ", ".join("?" for _ in columns)
    conn.executemany(
        f"INSERT INTO {table} ({', '.join(columns)}) VALUES ({placeholders})",
        [tuple(r[c] for c in columns) for r in records],
    )


def build_database(excel_path: Path = EXCEL_PATH, db_path: Path = DB_PATH) -> dict:
    """Rebuild the reference tables from the Excel file. Returns {table: row_count}.

    Only the six Excel tables are dropped and recreated. The tables the agent
    writes to (orders, callbacks, do-not-call requests, ...) are kept.
    """
    workbook = load_workbook(excel_path, data_only=True, read_only=True)
    counts = {}
    with sqlite3.connect(db_path) as conn:
        for sheet, (table, pk) in SHEETS.items():
            conn.execute(f"DROP TABLE IF EXISTS {table}")
            columns, records = read_sheet(workbook, sheet)
            create_and_fill(conn, table, pk, columns, records)
            counts[table] = len(records)
        ensure_operational_tables(conn)
    workbook.close()
    return counts


# ---------- data-quality checks ----------

def check_data_quality(conn) -> list[tuple[str, str]]:
    """Return a list of (level, message). level is 'ERROR' or 'NOTE'.

    ERROR = something that would break the agent (e.g. a retailer whose
            distributor has no stock data).
    NOTE  = a quirk worth knowing about but safe to work with.
    """
    findings = []

    def rows(sql):
        return conn.execute(sql).fetchall()

    def error_if_any(sql, message):
        bad = [r[0] for r in rows(sql)]
        if bad:
            findings.append(("ERROR", f"{message}: {bad}"))

    # Do the links between sheets hold up?
    error_if_any("SELECT DISTINCT retailer_id FROM purchase_history WHERE retailer_id NOT IN (SELECT retailer_id FROM retailers)",
                 "Purchase history for unknown retailers")
    error_if_any("SELECT DISTINCT sku_id FROM purchase_history WHERE sku_id NOT IN (SELECT sku_id FROM products)",
                 "Purchase history for unknown SKUs")
    error_if_any("SELECT DISTINCT sku_id FROM inventory WHERE sku_id NOT IN (SELECT sku_id FROM products)",
                 "Inventory for unknown SKUs")
    error_if_any("SELECT retailer_id FROM retailers WHERE retailer_id NOT IN (SELECT retailer_id FROM retailer_preferences)",
                 "Retailers with no preferences row")
    error_if_any("""SELECT r.retailer_id FROM retailers r
                    WHERE (SELECT COUNT(*) FROM inventory i WHERE i.distributor_id = r.distributor_id)
                          < (SELECT COUNT(*) FROM products)""",
                 "Retailers whose distributor lacks stock data for some SKUs")

    # Are the values sensible?
    error_if_any("SELECT sku_id FROM products WHERE distributor_billing_price_inr > mrp_inr",
                 "Billing price above MRP")
    error_if_any("""SELECT transaction_id FROM purchase_history
                    WHERE last_order_quantity_units < 0 OR previous_order_quantity_units < 0
                       OR average_monthly_quantity_units < 0 OR days_since_last_order < 0""",
                 "Negative quantities or days")
    error_if_any("""SELECT distributor_id || '/' || sku_id FROM inventory
                    WHERE (available_stock_units = 0) != (stock_status = 'Out of stock')""",
                 "Stock status disagrees with stock units")
    error_if_any("""SELECT r.retailer_id FROM retailers r JOIN retailer_preferences p USING (retailer_id)
                    WHERE r.preferred_language != p.preferred_language""",
                 "Preferred language differs between Retailer_Master and Retailer_Preferences")

    # Quirks worth knowing.
    for table, stated in README_STATED_COUNTS.items():
        actual = rows(f"SELECT COUNT(*) FROM {table}")[0][0]
        if actual != stated:
            findings.append(("NOTE", f"README says {stated} rows in {table}, workbook has {actual}"))

    low = rows("SELECT MIN(available_stock_units), MAX(available_stock_units) FROM inventory WHERE stock_status = 'Low stock'")[0]
    findings.append(("NOTE", f"'Low stock' means 1-15 units in this data (observed range {low[0]}-{low[1]})"))

    dnc = [r[0] for r in rows("SELECT retailer_id FROM retailer_preferences WHERE do_not_call_flag = 1")]
    findings.append(("NOTE", f"Do-not-call retailers (agent must never call): {dnc}"))

    return findings


def main():
    print(f"Reading {EXCEL_PATH.name} ...")
    counts = build_database()
    print(f"Built {DB_PATH.name} with these tables:")
    for table, n in counts.items():
        print(f"  {table:<22} {n:>5} rows")

    with sqlite3.connect(DB_PATH) as conn:
        findings = check_data_quality(conn)
    errors = [m for lvl, m in findings if lvl == "ERROR"]
    print(f"\nData-quality checks: {len(errors)} error(s)")
    for level, message in findings:
        print(f"  [{level}] {message}")


if __name__ == "__main__":
    main()
