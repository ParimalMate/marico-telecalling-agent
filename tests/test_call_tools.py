"""Tests for Step 3A (call session + tools).

These call the tools directly, the way the model will, and check that each rule
holds no matter what the model tries. Retailer R003 (Friends Provisions,
distributor D001) is used throughout:
  P001 Parachute 500 ml  - 134 in stock
  P009 Saffola Oats 500 g - 13 in stock
  P012 Livon Serum 100 ml - 0 in stock (out of stock at D001)

Run:  .venv/bin/python -m pytest -v
"""
import json

import pytest

from app.call_tools import TOOLS, CallSession
from app.db import connect
from app.load_data import build_database


@pytest.fixture
def db(tmp_path):
    db_path = tmp_path / "test.db"
    build_database(db_path=db_path)
    conn = connect(db_path)
    yield conn
    conn.close()


@pytest.fixture
def call(db):
    s = CallSession(db, "R003")
    s.verify_identity(confirmed=True, note="owner")
    return s


def count(db, table):
    return db.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]


# ---------- the happy path (CS01) ----------

def test_full_order_flow_creates_a_correct_order_record(db, call):
    assert call.set_item("P001", 10, "piece")["ok"]
    assert call.read_back_order()["order_value_inr"] == 10 * 176
    call.new_retailer_turn()                    # the retailer hears it and replies
    result = call.confirm_order("haan, bhej do")
    assert result["ok"]
    order = result["order"]
    assert order["retailer_id"] == "R003" and order["distributor_id"] == "D001"
    assert order["lines"] == [{"sku_id": "P001", "product": "Parachute Coconut Oil 500 ml", "quantity": 10,
                               "unit": "piece", "unit_price_inr": 176, "line_value_inr": 1760}]
    assert order["order_value_inr"] == 1760 and order["status"] == "CONFIRMED"
    assert order["confirmation_quote"] == "haan, bhej do"
    # Stored in the database, including the full JSON record.
    row = db.execute("SELECT * FROM orders").fetchone()
    assert json.loads(row["order_json"])["order_id"] == order["order_id"]
    assert count(db, "order_lines") == 1
    assert call.end_call("ORDER_PLACED", "Ordered 10 Parachute 500 ml.")["ok"]
    assert db.execute("SELECT outcome, order_id FROM call_log").fetchone()[:] == ("ORDER_PLACED", order["order_id"])


# ---------- identity (CS15) ----------

def test_nothing_private_before_identity_is_confirmed(db):
    s = CallSession(db, "R003")
    for result in (s.get_call_brief(), s.set_item("P001", 5, "piece"), s.read_back_order(), s.offer_cross_sell()):
        assert not result["ok"] and "Identity not confirmed" in result["error"]
        assert "suggest_first" not in result


def test_wrong_person_gets_no_data_and_call_ends_as_wrong_person(db):
    s = CallSession(db, "R003")
    s.verify_identity(confirmed=False, note="says this is a mobile shop")
    for result in (s.get_call_brief(), s.set_item("P001", 5, "piece")):
        assert not result["ok"]
    assert s.end_call("WRONG_PERSON", "Wrong number.")["ok"]


def test_do_not_call_retailer_cannot_be_called(db):
    with pytest.raises(PermissionError):
        CallSession(db, "R001")


# ---------- stock (CS03, CS13) ----------

def test_out_of_stock_item_is_refused_with_alternatives(call):
    result = call.set_item("P012", 3, "piece")
    assert not result["ok"] and "out of stock" in result["error"]
    assert result["alternatives_in_stock"] == ["P013"]
    assert call.lines == {}


def test_more_than_stock_is_refused_and_available_quantity_given(call):
    result = call.set_item("P009", 20, "piece")
    assert not result["ok"] and result["available_units"] == 13
    assert call.set_item("P009", 13, "piece")["ok"]


# ---------- quantities and units (CS04, CS07) ----------

def test_changing_quantity_replaces_it(call):
    call.set_item("P001", 10, "piece")
    call.set_item("P001", 15, "piece")
    assert call.lines == {"P001": 15}
    assert call.read_back_order()["lines"][0]["quantity"] == 15


def test_boxes_are_refused_and_never_guessed(call):
    for unit in ("box", "carton", "peti", "unclear"):
        result = call.set_item("P001", 2, unit)
        assert not result["ok"] and "Ask the retailer how many pieces" in result["error"]
    assert call.lines == {}


def test_dozen_is_converted_to_pieces(call):
    call.set_item("P001", 2, "dozen")
    assert call.lines == {"P001": 24}


def test_quantity_zero_removes_item(call):
    call.set_item("P001", 5, "piece")
    call.set_item("P001", 0, "piece")
    assert call.lines == {}


# ---------- read-back and confirmation (CS17) ----------

def test_cannot_confirm_without_read_back(call):
    call.set_item("P001", 5, "piece")
    result = call.confirm_order("yes")
    assert not result["ok"] and "read back" in result["error"]


def test_change_after_read_back_requires_new_read_back(db, call):
    call.set_item("P001", 5, "piece")
    call.read_back_order()
    call.set_item("P001", 8, "piece")          # retailer corrects the summary
    assert not call.confirm_order("yes")["ok"]
    assert call.read_back_order()["lines"][0]["quantity"] == 8
    call.new_retailer_turn()
    order = call.confirm_order("haan theek hai")["order"]
    assert order["lines"][0]["quantity"] == 8
    assert count(db, "orders") == 1


def test_confirmed_order_cannot_be_changed_or_confirmed_twice(call):
    call.set_item("P001", 5, "piece")
    call.read_back_order()
    call.new_retailer_turn()
    call.confirm_order("yes")
    assert not call.set_item("P001", 9, "piece")["ok"]
    assert not call.confirm_order("yes")["ok"]


# ---------- cross-sell (CS14) ----------

def test_cross_sell_only_after_an_item_and_only_once(call):
    assert not call.offer_cross_sell()["ok"]                 # nothing ordered yet
    call.set_item("P001", 5, "piece")
    first = call.offer_cross_sell()
    assert first["ok"] and first["cross_sell"]["sku_id"] == "P013"
    assert not call.offer_cross_sell()["ok"]                 # second offer refused


def test_no_cross_sell_after_a_complaint(call):
    call.log_complaint("Last order came short by 2 pieces", "P001")
    call.set_item("P001", 5, "piece")
    assert not call.offer_cross_sell()["ok"]


# ---------- discounts (CS08) ----------

def test_there_is_no_discount_tool():
    names = {t["name"] for t in TOOLS}
    assert not any("discount" in n or "price" in n for n in names)


# ---------- records and outcomes (CS02, CS06, CS10, CS16, CS19) ----------

def test_callback_is_recorded_and_no_order_created(db, call):
    call.schedule_callback("today after 5 PM", "busy right now")
    assert call.end_call("CALLBACK", "Busy, call after 5.")["ok"]
    assert count(db, "callbacks") == 1 and count(db, "orders") == 0


def test_do_not_call_request_blocks_future_calls(db, call):
    call.set_do_not_call("Retailer asked not to be called again")
    call.end_call("DO_NOT_CALL", "Asked not to be called.")
    with pytest.raises(PermissionError):
        CallSession(db, "R003")


def test_do_not_call_survives_reloading_the_excel_data(db, call, tmp_path):
    call.set_do_not_call("asked")
    build_database(db_path=tmp_path / "test.db")              # rebuild reference data
    assert count(db, "dnc_requests") == 1
    with pytest.raises(PermissionError):
        CallSession(db, "R003")


def test_complaint_escalation_and_insight_are_recorded(db, call):
    call.log_complaint("Wrong quantity delivered last time", "P001")
    call.escalate_to_human("complaint", "Wants someone to sort out the short delivery")
    call.log_insight("competitor_activity", "Competitor coconut oil offering 1+1 this week", "")
    assert (count(db, "complaints"), count(db, "escalations"), count(db, "insights")) == (1, 1, 1)
    assert call.end_call("ESCALATED", "Complaint escalated.")["ok"]


def test_outcome_must_match_what_happened(call):
    assert not call.end_call("ORDER_PLACED", "x")["ok"]       # no order
    assert not call.end_call("CALLBACK", "x")["ok"]           # no callback
    assert not call.end_call("ESCALATED", "x")["ok"]          # no escalation
    call.set_item("P001", 5, "piece"); call.read_back_order(); call.new_retailer_turn(); call.confirm_order("yes")
    assert not call.end_call("NO_ORDER", "x")["ok"]           # an order exists
    assert call.end_call("ORDER_PLACED", "ok")["ok"]


def test_unconfirmed_items_are_discarded_when_call_ends(db, call):
    call.set_item("P001", 5, "piece")
    result = call.end_call("NO_ORDER", "Retailer changed their mind.")
    assert result["discarded_unconfirmed_items"] == ["P001"]
    assert count(db, "orders") == 0


def test_nothing_works_after_the_call_ends(call):
    call.end_call("NO_ORDER", "Not interested.")
    assert not call.set_item("P001", 5, "piece")["ok"]
    assert not call.schedule_callback("tomorrow", "x")["ok"]


# ---------- tool definitions ----------

def test_every_tool_definition_matches_a_method():
    for t in TOOLS:
        assert callable(getattr(CallSession, t["name"]))
        schema = t["input_schema"]
        assert schema["additionalProperties"] is False
        assert set(schema["required"]) == set(schema["properties"])


# ---------- tolerating sloppy arguments from weaker models ----------

def test_numbers_and_booleans_sent_as_text_are_accepted(db):
    s = CallSession(db, "R003")
    assert s.run_tool("verify_identity", {"confirmed": "true"})["ok"]          # optional 'note' left out
    assert s.run_tool("set_item", {"sku_id": "P001", "quantity": "12", "unit": "piece"})["ok"]
    assert s.run_tool("set_item", {"sku_id": "P009", "quantity": 3.0, "unit": "piece", "extra": 1})["ok"]
    assert s.lines == {"P001": 12, "P009": 3}


def test_bad_arguments_are_refused_with_a_reason(call):
    assert "whole number" in call.run_tool("set_item", {"sku_id": "P001", "quantity": 2.5, "unit": "piece"})["error"]
    assert "whole number" in call.run_tool("set_item", {"sku_id": "P001", "quantity": "das", "unit": "piece"})["error"]
    assert "Missing argument 'unit'" in call.run_tool("set_item", {"sku_id": "P001", "quantity": 5})["error"]
    assert call.lines == {}


def test_confirming_identity_hands_over_the_brief_and_wrong_person_gets_none(db):
    s = CallSession(db, "R003")
    result = s.verify_identity(confirmed=True)
    pitched = [r["sku_id"] for r in result["brief"]["suggest_first"]]
    assert pitched and all("last_order_qty" in r for r in result["brief"]["suggest_first"])
    wrong = CallSession(db, "R003").verify_identity(confirmed=False)
    assert "brief" not in wrong


# ---------- unclear speech (CS18) and product variants (CS12) ----------

def test_nothing_is_added_or_confirmed_while_speech_is_unclear(call):
    call.unclear_input = True
    result = call.set_item("P001", 10, "piece")
    assert not result["ok"] and "repeat" in result["error"]
    call.unclear_input = False
    call.set_item("P001", 10, "piece")
    call.read_back_order()
    call.new_retailer_turn()
    call.unclear_input = True
    assert not call.confirm_order("haan... [unclear]")["ok"]
    call.unclear_input = False
    assert call.confirm_order("haan bhej do")["ok"]


def test_check_stock_lists_other_sizes_and_variants(call):
    result = call.check_stock("P002")            # Parachute Coconut Oil 200 ml
    listed = " ".join(result["other_sizes_and_variants"])
    for sku in ("P001", "P003", "P004", "P005"):   # other sizes + 200 ml Advansed variants
        assert sku in listed
    assert "P017" not in listed                  # Nihar is a different brand


def test_inferred_product_with_variants_is_refused_until_confirmed(call):
    result = call.set_item("P002", 6, "piece", exact_product_confirmed=False)
    assert not result["ok"] and "Ask which one" in result["error"]
    assert "Parachute Advansed Jasmine 200 ml" in result["error"]
    assert call.lines == {}
    assert call.set_item("P002", 6, "piece", exact_product_confirmed=True)["ok"]


def test_product_without_variants_needs_no_confirmation(call):
    # Set Wet Deodorant has no other sizes or variants, so there is nothing to confuse it with.
    assert call.set_item("P015", 2, "piece", exact_product_confirmed=False)["ok"]


def test_confirm_needs_the_retailer_to_hear_the_read_back(call):
    """Reading back and confirming in the same breath means the retailer never heard it."""
    call.set_item("P001", 5, "piece")
    call.read_back_order()
    result = call.confirm_order("haan")
    assert not result["ok"] and "not heard the read-back" in result["error"]
    call.new_retailer_turn()                    # now they have heard it and said yes
    assert call.confirm_order("haan")["ok"]


def test_order_needs_a_clear_yes_not_just_thats_all(call):
    """'Bas itna hi' (that's all) is not a yes to the order."""
    call.set_item("P001", 10, "piece")
    call.read_back_order()
    call.new_retailer_turn()
    call.transcript.append({"speaker": "retailer", "text": "Bas itna hi"})
    result = call.confirm_order("Bas itna hi")
    assert not result["ok"] and "not a clear yes" in result["error"]
    call.transcript.append({"speaker": "retailer", "text": "Haan, bhej do"})
    assert call.confirm_order("Haan, bhej do")["ok"]


def test_clear_yes_in_several_languages():
    from app.call_tools import is_clear_yes
    for yes in ("Haan, theek hai, bhej do", "Yes, confirm it", "Sari, anuppunga", "Ho, pathva", "हाँ भेज दो", "ओके"):
        assert is_clear_yes(yes), yes
    for no in ("Bas itna hi", "Nahi", "नहीं जी", "aur kuch nahi", "ek minute"):
        assert not is_clear_yes(no), no
