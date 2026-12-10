"""Tests for the call server (app/server.py).

A scripted fake model plays the agent, so no API key or network is needed.
"""
import pytest
from fastapi.testclient import TestClient

from app.llm import LLMReply, ToolCall
from app.load_data import build_database
from app.server import create_app, is_unclear


class FakeConversation:
    """Stands in for the model: returns scripted replies in order."""
    def __init__(self, script):
        self.script, self.heard = script, []

    def add_user(self, text):
        self.heard.append(text)

    def add_note(self, text):
        self.heard.append(text)

    def add_tool_results(self, results):
        pass

    def generate(self, json_schema=None):
        return self.script.pop(0)


def say(text):
    return LLMReply(text=text)


def tools(*calls):
    return LLMReply(text="", tool_calls=[ToolCall(f"t{i}", name, args) for i, (name, args) in enumerate(calls)])


@pytest.fixture
def make_client(tmp_path):
    """make_client(script) -> (TestClient, the fake conversation) for one scripted call."""
    db_path = tmp_path / "test.db"
    build_database(db_path=db_path)

    def make(script, conversation_class=FakeConversation):
        fake = conversation_class(list(script))
        app = create_app(new_conv=lambda *a, **k: fake, db_path=db_path)
        return TestClient(app), fake
    return make


ORDER_CALL = [
    tools(("verify_identity", {"confirmed": True, "note": "owner"})),
    say("Namaste ji, Asha bol rahi hoon Marico se. Abhi baat ho sakti hai?"),
    tools(("set_item", {"sku_id": "P001", "quantity": 10, "unit": "piece"}),
          ("read_back_order", {})),
    say("Parachute 500 ml, 10 piece, total 1760 rupaye. Confirm kar doon?"),
    tools(("confirm_order", {"retailer_words": "haan bhej do"}),
          ("end_call", {"outcome": "ORDER_PLACED", "summary": "10 Parachute 500 ml"})),
    say("Dhanyavaad ji!"),
]


def test_a_whole_order_call_over_http(make_client):
    client, fake = make_client(ORDER_CALL)
    started = client.post("/calls", json={"retailer_id": "r003"})
    assert started.status_code == 201
    call = started.json()
    assert call["retailer_name"] and call["ended"] is False and call["order"]["lines"] == []
    cid = call["call_id"]

    r = client.post(f"/calls/{cid}/say", json={"text": "Haan ji, Friends Provisions", "confidence": 0.95}).json()
    assert r["reply"].startswith("Namaste ji") and r["tools"][0]["name"] == "verify_identity"

    r = client.post(f"/calls/{cid}/say", json={"text": "Parachute 500 ml, 10 piece", "confidence": 0.9}).json()
    assert r["order"]["order_value_inr"] == 1760 and r["read_back_done"] is True

    r = client.post(f"/calls/{cid}/say", json={"text": "haan bhej do", "confidence": 0.9}).json()
    assert r["ended"] and r["outcome"] == "ORDER_PLACED" and r["order_id"].startswith("ORD-")
    assert all(t["ok"] for t in r["tools"])

    # The live state can be read at any time, and a finished call takes no more turns.
    assert client.get(f"/calls/{cid}").json()["order_id"] == r["order_id"]
    assert client.post(f"/calls/{cid}/say", json={"text": "hello?"}).status_code == 409


def test_low_confidence_speech_counts_as_unclear(make_client):
    """Speech recognition unsure -> the tools refuse to change the order (CS18's guard)."""
    client, _ = make_client([
        tools(("verify_identity", {"confirmed": True, "note": ""})),
        say("Namaste ji!"),
        tools(("set_item", {"sku_id": "P001", "quantity": 10, "unit": "piece"})),   # refused: unclear
        say("Maaf kijiye, awaaz saaf nahi aayi. Kaunsa product aur kitne piece?"),
    ])
    cid = client.post("/calls", json={"retailer_id": "R003"}).json()["call_id"]
    client.post(f"/calls/{cid}/say", json={"text": "Haan ji", "confidence": 0.9})
    r = client.post(f"/calls/{cid}/say", json={"text": "para... das bottle", "confidence": 0.3}).json()
    assert r["tools"][0]["ok"] is False and "repeat" in r["tools"][0]["error"]
    assert r["order"]["lines"] == []


def test_is_unclear():
    assert is_unclear("haan", 0.3) is True
    assert is_unclear("haan", 0.8) is False
    assert is_unclear("haan", None) is None      # typed text: unknown, fall back to [unclear] markers
    assert is_unclear("haan", 0) is None         # some browsers send 0 when they don't know
    assert is_unclear("   ", 0.9) is True        # nothing was heard


def test_hang_up_gives_a_wrap_up_turn_and_always_ends_the_call(make_client):
    client, fake = make_client([
        tools(("verify_identity", {"confirmed": True, "note": ""})),
        say("Namaste ji, abhi baat ho sakti hai?"),
        say("Theek hai ji."),          # wrap-up turn where the agent forgets to call end_call
    ])
    cid = client.post("/calls", json={"retailer_id": "R003"}).json()["call_id"]
    client.post(f"/calls/{cid}/say", json={"text": "Haan ji"})
    r = client.post(f"/calls/{cid}/hang-up", json={"last_words": "Abhi busy hoon"}).json()
    assert "Abhi busy hoon" in fake.heard[-1] and "hung up" in fake.heard[-1]
    assert r["ended"] and r["outcome"] == "NO_ORDER"   # closed by the system


def test_do_not_call_and_unknown_retailers_are_refused(make_client):
    client, _ = make_client([])
    assert client.post("/calls", json={"retailer_id": "R001"}).status_code == 403   # on the DNC list
    assert client.post("/calls", json={"retailer_id": "R999"}).status_code == 404
    assert client.get("/calls/NOPE").status_code == 404


def test_retailer_list_marks_do_not_call(make_client):
    client, _ = make_client([])
    rows = {r["retailer_id"]: r for r in client.get("/retailers").json()}
    assert rows["R001"]["do_not_call"] is True and rows["R003"]["do_not_call"] is False
    assert rows["R003"]["name"] and rows["R003"]["language"]


def test_model_errors_become_a_clear_503(make_client):
    """A rate limit or network problem shows as a readable message, not a crash."""
    class RateLimitError(Exception):   # same class name as the SDKs' error
        pass

    class Broken(FakeConversation):
        def generate(self, json_schema=None):
            raise RateLimitError("429")

    client, _ = make_client([], conversation_class=Broken)
    cid = client.post("/calls", json={"retailer_id": "R003"}).json()["call_id"]
    r = client.post(f"/calls/{cid}/say", json={"text": "Haan ji"})
    assert r.status_code == 503 and "rate limit" in r.json()["detail"]


def test_call_page_and_dashboard(make_client):
    client, _ = make_client(ORDER_CALL)
    assert "Marico AI Telecalling Agent" in client.get("/").text
    cid = client.post("/calls", json={"retailer_id": "R003"}).json()["call_id"]
    for text in ("Haan ji", "Parachute 500 ml, 10 piece", "haan bhej do"):
        client.post(f"/calls/{cid}/say", json={"text": text})
    d = client.get("/dashboard").json()
    assert d["kpis"]["orders"] == 1 and d["kpis"]["order_value_inr"] == 1760 and d["kpis"]["conversion_pct"] == 100.0
    assert d["orders"][0]["lines"][0]["sku_id"] == "P001" and d["outcomes"] == {"ORDER_PLACED": 1}


def test_dashboard_gives_readable_order_details(make_client):
    client, _ = make_client(ORDER_CALL)
    cid = client.post("/calls", json={"retailer_id": "R003"}).json()["call_id"]
    for text in ("Haan ji", "Parachute 500 ml, 10 piece", "haan bhej do"):
        client.post(f"/calls/{cid}/say", json={"text": text})
    d = client.get("/dashboard").json()
    order = d["orders"][0]
    assert order["city"] and order["distributor_id"] and order["pieces"] == 10
    assert order["lines"][0]["brand"] == "Parachute" and order["record"]["order_id"] == order["order_id"]
    assert order["transcript"] and order["transcript"][0]["text"] == "Haan ji"
    assert d["kpis"]["avg_order_value_inr"] == 1760 and d["kpis"]["pieces"] == 10
    assert d["top_products"][0]["product"].startswith("Parachute") and d["calls"][0]["transcript"]
