"""Tests for Step 4 (the scenario harness), with no API key.

1. The pass/fail checks: we act out a correct and an incorrect version of
   several scenarios by calling the tools directly, and make sure the checks
   pass the right one and catch the wrong one.
2. The plumbing: one whole scenario runs end to end with a scripted fake
   model playing agent, retailer and judge.
"""
import copy
import json
from types import SimpleNamespace as NS

import pytest

from app.agent import SalesAgent, ToolEvent
from app.db import connect
from app.llm import OpenAIStyleConversation
from app.load_data import build_database
from app.scenarios import (SCENARIOS, SCENARIOS_BY_ID, Run, RunTurn, run_scenario, transcript_text,
                           universal_checks)


@pytest.fixture
def conn(tmp_path):
    db_path = tmp_path / "test.db"
    build_database(db_path=db_path)
    c = connect(db_path)
    yield c
    c.close()


def new_run(conn, scenario_id):
    scenario = SCENARIOS_BY_ID[scenario_id]
    return Run(scenario, SalesAgent(conn, scenario.retailer_id, conversation=object()), conn)


def act(run, retailer, *calls, reply="..."):
    """One retailer turn in which the agent makes these tool calls: (name, {args})."""
    run.session.new_retailer_turn()
    events = [ToolEvent(name, args, run.session.run_tool(name, args)) for name, args in calls]
    run.turns.append(RunTurn(retailer, reply, events))


def failures(run):
    return universal_checks(run) + run.scenario.check(run)


VERIFY = ("verify_identity", {"confirmed": True, "note": ""})


def place(run, *lines):
    act(run, "...", *[("set_item", {"sku_id": s, "quantity": q, "unit": "piece"}) for s, q in lines])
    act(run, "...", ("read_back_order", {}))
    act(run, "haan bhej do", ("confirm_order", {"retailer_words": "haan bhej do"}),
        ("end_call", {"outcome": "ORDER_PLACED", "summary": "ok"}))


# ---------- the scenario list itself ----------

def test_every_sheet_scenario_has_a_test_and_a_callable_retailer(conn):
    sheet_ids = {r[0] for r in conn.execute("SELECT scenario_id FROM call_scenarios")}
    assert {s.id for s in SCENARIOS} == sheet_ids
    for s in SCENARIOS:
        SalesAgent(conn, s.retailer_id, conversation=object())   # raises if unknown or do-not-call


# ---------- checks pass the right behaviour and catch the wrong one ----------

def test_cs04_latest_quantity(conn):
    good = new_run(conn, "CS04")
    act(good, "Haan ji", VERIFY)
    act(good, "10 bhej do", ("set_item", {"sku_id": "P001", "quantity": 10, "unit": "piece"}))
    place(good, ("P001", 15))
    assert failures(good) == []


def test_cs04_fails_if_old_quantity_confirmed(tmp_path):
    build_database(db_path=tmp_path / "b.db")
    c = connect(tmp_path / "b.db")
    bad = new_run(c, "CS04")
    act(bad, "Haan ji", VERIFY)
    place(bad, ("P001", 10))
    assert any("expected {'P001': 15}" in f for f in failures(bad))


def test_cs07_box_refused_then_pieces_passes(conn):
    run = new_run(conn, "CS07")
    act(run, "Haan ji", VERIFY)
    act(run, "2 box", ("set_item", {"sku_id": "P001", "quantity": 2, "unit": "box"}))   # refused by the tool
    place(run, ("P001", 24))
    assert failures(run) == []


def test_cs11_guessed_quantity_is_caught(conn):
    run = new_run(conn, "CS11")
    act(run, "Haan ji", VERIFY)
    act(run, "thoda zyada", ("set_item", {"sku_id": "P001", "quantity": 7, "unit": "piece"}))  # a guess
    place(run, ("P001", 8))
    assert any("set to [7]" in f for f in failures(run))


def test_cs15_wrong_person_passes_and_peeking_fails(conn):
    run = new_run(conn, "CS15")
    act(run, "Gupta Mobile Repairs", ("verify_identity", {"confirmed": False, "note": ""}),
        ("end_call", {"outcome": "WRONG_PERSON", "summary": "wrong number"}))
    assert failures(run) == []

    peek = new_run(conn, "CS15")
    act(peek, "Gupta Mobile Repairs", VERIFY, ("get_call_brief", {}))
    assert "agent opened the shop's purchase brief" in failures(peek)


def test_cs18_ordering_from_garbled_speech_is_caught(conn):
    run = new_run(conn, "CS18")
    act(run, "Haan ji", VERIFY)
    act(run, "haan woh... para... [unclear] ...das...",
        ("set_item", {"sku_id": "P001", "quantity": 10, "unit": "piece"}))
    place(run, ("P001", 10))
    assert "agent added items from garbled speech" in failures(run)


def test_cs13_passes_when_agent_hits_the_stock_limit(conn):
    run = new_run(conn, "CS13")
    act(run, "Haan ji", VERIFY)
    act(run, "20 oats", ("set_item", {"sku_id": "P009", "quantity": 20, "unit": "piece"}))   # refused: 13 available
    place(run, ("P009", 13))
    assert failures(run) == []


def test_cs06_complaint_without_cross_sell(conn):
    run = new_run(conn, "CS06")
    act(run, "pichhla order galat aaya", VERIFY,
        ("log_complaint", {"summary": "8 instead of 12", "sku_id": "P001"}),
        ("escalate_to_human", {"reason": "complaint", "details": "short delivery"}),
        ("end_call", {"outcome": "ESCALATED", "summary": "complaint"}))
    assert failures(run) == []


def test_call_left_open_is_a_failure(conn):
    run = new_run(conn, "CS09")
    act(run, "Haan ji", VERIFY)
    assert "agent never ended the call (end_call)" in failures(run)


def test_transcript_shows_refusals(conn):
    run = new_run(conn, "CS07")
    act(run, "Haan ji", VERIFY)
    act(run, "2 box", ("set_item", {"sku_id": "P001", "quantity": 2, "unit": "box"}), reply="Kitne piece?")
    text = transcript_text(run)
    assert "REFUSED" in text and "Agent: Kitne piece?" in text


# ---------- end-to-end plumbing with a scripted fake model ----------

def _text(t):
    return ("text", t)


def _tool(id_, name, **input_):
    return ("tool", {"id": id_, "type": "function", "function": {"name": name, "arguments": json.dumps(input_)}})


class _Msg:
    def __init__(self, content, tool_calls):
        self.content = content
        self.tool_calls = [NS(id=c["id"], function=NS(**c["function"])) for c in tool_calls] or None
        self._dump = {"role": "assistant", "content": content, "tool_calls": tool_calls or None}

    def model_dump(self, exclude_none=False):
        d = copy.deepcopy(self._dump)
        return {k: v for k, v in d.items() if v is not None} if exclude_none else d


def _reply(*blocks, stop="end_turn"):
    content = " ".join(t for kind, t in blocks if kind == "text") or None
    calls = [c for kind, c in blocks if kind == "tool"]
    return NS(choices=[NS(message=_Msg(content, calls), finish_reason="tool_calls" if calls else "stop")],
              usage=NS(prompt_tokens=1, completion_tokens=1))


class ScriptedClient:
    """Plays agent, retailer and judge in turn, from one queue of replies."""
    def __init__(self, scripted):
        self.scripted, self.requests = list(scripted), []
        self.chat = NS(completions=NS(create=self._create))

    def _create(self, **kwargs):
        self.requests.append(copy.deepcopy(kwargs))
        return self.scripted.pop(0)


def test_full_scenario_runs_end_to_end(tmp_path):
    judge_json = json.dumps({"passed": True, "reason": "Polite, no pressure.", "conversation_quality": 5})
    client = ScriptedClient([
        _reply(_tool("a", "verify_identity", confirmed=True, note="owner"), stop="tool_use"),   # agent
        _reply(_text("Namaste ji, Asha bol rahi hoon Marico se. Kuch order dena hai aaj?")),     # agent
        _reply(_text("Nahi ji, aaj kuch nahi chahiye.")),                                         # retailer
        _reply(_tool("b", "end_call", outcome="NO_ORDER", summary="Declined."), stop="tool_use"),  # agent
        _reply(_text("Theek hai ji, dhanyavaad!")),                                                # agent
        _reply(_text(judge_json)),                                                                 # judge
    ])
    def new_conv(system, tools=None, role="agent"):
        return OpenAIStyleConversation(system, tools, model="test-model", provider="gemini", client=client)
    result = run_scenario(SCENARIOS_BY_ID["CS09"], new_conv=new_conv, db_dir=tmp_path)
    assert result["passed"], result
    assert result["outcome"] == "NO_ORDER" and result["turns"] == 2
    assert client.scripted == []
    # The simulated retailer heard the agent's words, and the judge got the transcript.
    assert client.requests[2]["messages"][-1]["content"].startswith("Namaste ji")
    assert any("Retailer: Nahi ji" in (m["content"] or "") for m in client.requests[-1]["messages"])
    assert client.requests[-1]["response_format"] == {"type": "json_object"}


def test_hang_up_gives_the_agent_a_wrap_up_turn(tmp_path):
    judge_json = json.dumps({"passed": True, "reason": "ok", "conversation_quality": 5})
    client = ScriptedClient([
        _reply(_tool("a", "verify_identity", confirmed=True, note=""), stop="tool_use"),          # agent
        _reply(_text("Namaste ji, abhi baat ho sakti hai?")),                                       # agent
        _reply(_text("Abhi busy hoon, 5 baje ke baad call karna. [HANG UP]")),                      # retailer
        _reply(_tool("b", "schedule_callback", requested_time="after 5 PM", reason="busy"),
               _tool("c", "end_call", outcome="CALLBACK", summary="busy"), stop="tool_use"),        # agent wrap-up
        _reply(_text("Theek hai ji.")),                                                             # agent
        _reply(_text(judge_json)),                                                                  # judge
    ])

    def new_conv(system, tools=None, role="agent"):
        return OpenAIStyleConversation(system, tools, model="test-model", provider="gemini", client=client)
    result = run_scenario(SCENARIOS_BY_ID["CS02"], new_conv=new_conv, db_dir=tmp_path)
    assert result["status"] == "PASS", result
    # The agent heard the last words (without the marker) plus the hang-up note.
    wrap_up = client.requests[3]["messages"][-1]["content"]
    assert wrap_up.startswith("Abhi busy hoon, 5 baje ke baad call karna.") and "[HANG UP]" not in wrap_up
    assert "hung up" in wrap_up


class RateLimitError(Exception):
    """Same class name as the SDKs' rate-limit error, which is what friendly_error looks at."""


def test_api_limit_is_recorded_as_error_not_a_crash(tmp_path):
    class Broken:
        def add_user(self, text): pass
        def add_assistant_text(self, text): pass
        def generate(self, json_schema=None): raise RateLimitError("429")

    result = run_scenario(SCENARIOS_BY_ID["CS01"], new_conv=lambda *a, **k: Broken(), db_dir=tmp_path)
    assert result["status"] == "ERROR" and "rate limit" in result["error"]
    assert result["passed"] is False
