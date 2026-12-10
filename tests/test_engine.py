"""Tests for Step 2 (business engine).

Like the Step 1 tests, each test runs against a fresh database built in a
temporary folder. Where a test checks a rule "for every shop", it loops over
all 100 retailers in the real data.

Run:  .venv/bin/python -m pytest -v
"""
import pytest

from app.db import connect
from app.engine import (
    MIN_CALL_VALUE_RATIO, PITCH_COUNT, SUBSTITUTE_GROUPS,
    alternatives, call_plan, cross_sell, data_as_of, needed_but_out_of_stock,
    recommend, retailer_profile, stock_for, suggest_quantity,
)
from app.load_data import build_database


@pytest.fixture(scope="module")
def db(tmp_path_factory):
    db_path = tmp_path_factory.mktemp("engine") / "test.db"
    build_database(db_path=db_path)
    conn = connect(db_path)
    yield conn
    conn.close()


@pytest.fixture(scope="module")
def all_retailers(db):
    return [r[0] for r in db.execute("SELECT retailer_id FROM retailers")]


# ---------- the quantity formula ----------

def test_suggest_quantity_tops_up_to_the_next_order():
    # Sells 1 a day. Bought 15, 10 days ago -> ~5 left. Orders every 12 days -> needs 12.
    qty, left = suggest_quantity(last_qty=15, monthly_avg=30, days_since=10, cycle_days=12)
    assert left == 5
    assert qty == 7          # 12 needed - 5 left


def test_suggest_quantity_is_zero_when_shelf_still_has_enough():
    qty, left = suggest_quantity(last_qty=30, monthly_avg=30, days_since=5, cycle_days=12)
    assert left == 25
    assert qty == 0


def test_estimated_left_never_goes_negative():
    qty, left = suggest_quantity(last_qty=5, monthly_avg=30, days_since=40, cycle_days=10)
    assert left == 0
    assert qty == 10


def test_data_today_is_the_inventory_snapshot_date(db):
    assert data_as_of(db) == "2026-11-20"


# ---------- recommendations: the hard rules ----------

def test_recommendations_never_exceed_distributor_stock_or_include_out_of_stock(db, all_retailers):
    for rid in all_retailers:
        for rec in recommend(db, rid):
            stock = stock_for(db, rid, rec.sku_id)
            assert stock > 0, f"{rid} offered out-of-stock {rec.sku_id}"
            assert 1 <= rec.suggested_qty <= stock, f"{rid}/{rec.sku_id}: {rec.suggested_qty} > {stock}"


def test_recommendations_are_priced_at_billing_price_not_mrp(db, all_retailers):
    prices = {r["sku_id"]: r for r in db.execute("SELECT * FROM products")}
    for rid in all_retailers[:20]:
        for rec in recommend(db, rid):
            assert rec.unit_price == prices[rec.sku_id]["distributor_billing_price_inr"]
            assert rec.line_value == rec.suggested_qty * rec.unit_price


def test_stock_comes_from_the_shops_own_distributor(db):
    # Livon Serum 100 ml (P012): D001 has none, D002 has some.
    r003 = retailer_profile(db, "R003")          # served by D001
    assert r003["distributor_id"] == "D001"
    assert stock_for(db, "R003", "P012") == 0
    d002_shop = db.execute("SELECT retailer_id FROM retailers WHERE distributor_id = 'D002' LIMIT 1").fetchone()[0]
    d002_stock = db.execute("SELECT available_stock_units FROM inventory WHERE distributor_id='D002' AND sku_id='P012'").fetchone()[0]
    assert stock_for(db, d002_shop, "P012") == d002_stock


def test_suggestion_is_capped_when_shop_needs_more_than_distributor_has(db):
    # R010 needs more Saffola Active 1 L (P008) than its distributor holds (6).
    rec = next(r for r in recommend(db, "R010") if r.sku_id == "P008")
    assert rec.available_stock == 6
    assert rec.suggested_qty == 6
    assert rec.limited_by_stock


def test_known_brief_for_r003(db):
    recs = {r.sku_id: r for r in recommend(db, "R003")}
    # Saffola Oats 500 g: last order 15, distributor has 13. We suggest 7, which fits.
    assert recs["P009"].last_order_qty == 15
    assert recs["P009"].suggested_qty == 7
    assert not recs["P009"].limited_by_stock
    # Parachute Advansed Jasmine was bought 7 days ago and is not due yet.
    assert "P004" not in recs


def test_pitch_list_is_top_four_with_preferred_brands_first(db, all_retailers):
    for rid in all_retailers:
        recs = recommend(db, rid)
        pitched = [r for r in recs if r.pitch]
        assert len(pitched) == min(PITCH_COUNT, len(recs))
        assert pitched == recs[:len(pitched)]
        # No non-preferred line may come before a preferred one.
        flags = [r.preferred_brand for r in recs]
        assert flags == sorted(flags, reverse=True), rid


# ---------- out of stock -> alternatives ----------

def test_alternatives_are_in_stock_and_genuine_substitutes(db, all_retailers):
    checked = 0
    for rid in all_retailers:
        for sku in needed_but_out_of_stock(db, rid):
            group = next((g for g in SUBSTITUTE_GROUPS if sku in g), set())
            for alt in alternatives(db, rid, sku):
                assert alt["sku_id"] in group and alt["sku_id"] != sku
                assert stock_for(db, rid, alt["sku_id"]) > 0
                checked += 1
    assert checked > 0


def test_livon_serum_alternative_is_the_smaller_serum_not_a_deodorant(db):
    alts = alternatives(db, "R006", "P012")
    assert [a["sku_id"] for a in alts] == ["P013"]


def test_alternative_is_similar_size_before_same_brand(db):
    # R059's distributor has no Parachute 500 ml. Nihar 500 ml (same size) beats a 200 ml Parachute.
    alts = alternatives(db, "R059", "P001")
    assert alts[0]["sku_id"] == "P018"


def test_product_without_substitutes_gets_none(db):
    assert alternatives(db, "R003", "P020") == []   # peanut butter


# ---------- cross-sell ----------

def test_cross_sell_rules_hold_for_every_shop(db, all_retailers):
    for rid in all_retailers:
        recs = recommend(db, rid)
        cs = cross_sell(db, rid, recs)
        opportunity = retailer_profile(db, rid)["cross_sell_opportunity"]
        if opportunity == "No clear opportunity":
            assert cs is None, rid
        if cs is None:
            continue
        assert cs.sku_id not in {r.sku_id for r in recs}, f"{rid}: cross-sell duplicates main order"
        assert 1 <= cs.suggested_qty <= stock_for(db, rid, cs.sku_id)


def test_cross_sell_for_r003_is_a_small_livon_trial(db):
    cs = cross_sell(db, "R003")
    assert cs.sku_id == "P013"           # Livon Serum 50 ml, never bought by R003
    assert cs.suggested_qty == 4         # Medium shop -> trial of 4


# ---------- who to call ----------

def test_do_not_call_shops_are_never_on_the_call_list(db):
    plan = call_plan(db)
    assert sorted(plan.do_not_call) == ["R001", "R025", "R082"]
    called = {t.retailer_id for t in plan.call + plan.deferred}
    assert called.isdisjoint(plan.do_not_call)


def test_call_list_is_highest_value_first_and_respects_threshold(db):
    plan = call_plan(db)
    values = [t.expected_order_value for t in plan.call]
    assert values == sorted(values, reverse=True)
    for t in plan.call:
        assert t.expected_order_value >= MIN_CALL_VALUE_RATIO * t.typical_order_value
    for t in plan.deferred:
        assert t.expected_order_value < MIN_CALL_VALUE_RATIO * t.typical_order_value


def test_every_shop_is_accounted_for(db):
    plan = call_plan(db)
    assert len(plan.call) + len(plan.deferred) + len(plan.do_not_call) == 100
