"""Tests for Step 1 (data layer).

Each test builds a fresh database in a temporary folder, so the tests never
depend on (or damage) the real data/marico.db.

Run:  .venv/bin/python -m pytest -v
"""
import pytest

from app.db import connect
from app.load_data import build_database, check_data_quality


@pytest.fixture
def db(tmp_path):
    db_path = tmp_path / "test.db"
    build_database(db_path=db_path)
    conn = connect(db_path)
    yield conn
    conn.close()


def count(db, table):
    return db.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]


def test_every_sheet_loaded_with_expected_row_counts(db):
    assert count(db, "retailers") == 100
    assert count(db, "products") == 20
    assert count(db, "purchase_history") == 1000
    assert count(db, "inventory") == 200          # 10 distributors x 20 SKUs
    assert count(db, "retailer_preferences") == 100
    assert count(db, "call_scenarios") == 19


def test_no_data_quality_errors(db):
    errors = [msg for level, msg in check_data_quality(db) if level == "ERROR"]
    assert errors == []


def test_values_match_the_excel_file(db):
    # Spot-check values copied straight from the workbook.
    p001 = db.execute("SELECT * FROM products WHERE sku_id = 'P001'").fetchone()
    assert p001["product_name"] == "Parachute Coconut Oil"
    assert p001["pack_size"] == "500 ml"
    assert p001["distributor_billing_price_inr"] == 176

    r003 = db.execute("SELECT * FROM retailers WHERE retailer_id = 'R003'").fetchone()
    assert r003["retailer_name"] == "Friends Provisions"
    assert r003["distributor_id"] == "D001"

    stock = db.execute(
        "SELECT * FROM inventory WHERE distributor_id = 'D001' AND sku_id = 'P012'"
    ).fetchone()
    assert stock["available_stock_units"] == 0
    assert stock["stock_status"] == "Out of stock"


def test_do_not_call_flag_is_stored_as_1_or_0(db):
    dnc = {r[0] for r in db.execute(
        "SELECT retailer_id FROM retailer_preferences WHERE do_not_call_flag = 1")}
    assert dnc == {"R001", "R025", "R082"}
    flags = {r[0] for r in db.execute("SELECT DISTINCT do_not_call_flag FROM retailer_preferences")}
    assert flags == {0, 1}


def test_dates_are_stored_as_yyyy_mm_dd_text(db):
    dates = [r[0] for r in db.execute("SELECT order_date FROM purchase_history")]
    assert all(isinstance(d, str) and len(d) == 10 and d[4] == "-" for d in dates)


def test_each_retailer_can_see_stock_for_every_product(db):
    # The agent checks stock via retailer -> distributor -> inventory.
    # This join must give 20 stock rows (one per SKU) for every retailer.
    rows = db.execute("""
        SELECT r.retailer_id, COUNT(i.sku_id) AS skus
        FROM retailers r JOIN inventory i ON i.distributor_id = r.distributor_id
        GROUP BY r.retailer_id
    """).fetchall()
    assert len(rows) == 100
    assert all(r["skus"] == 20 for r in rows)


def test_rebuilding_gives_the_same_result(tmp_path):
    db_path = tmp_path / "rebuild.db"
    first = build_database(db_path=db_path)
    second = build_database(db_path=db_path)
    assert first == second
