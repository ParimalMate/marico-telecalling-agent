"""Tests for the agent loop and the model layer (app/agent.py, app/llm.py).

No API key or network: a fake client stands in for the OpenAI-style provider
(Gemini/Groq/Ollama) and returns scripted replies.
"""
import copy
import json
from types import SimpleNamespace as NS

import pytest

from app import agent as agent_module
from app.agent import SalesAgent, build_system
from app.call_tools import TOOLS
from app.db import connect
from app.llm import OpenAIStyleConversation, to_openai_tools
from app.load_data import build_database


@pytest.fixture
def conn(tmp_path):
    db_path = tmp_path / "test.db"
    build_database(db_path=db_path)
    c = connect(db_path)
    yield c
    c.close()


# ---------- shorthand for scripted model replies ----------

def text(t):
    return ("text", t)


def tool(id_, name, **input_):
    return ("tool", oa_call(id_, name, input_))


def reply(*blocks, stop="end_turn"):
    """A scripted model reply made of text and tool-call blocks (OpenAI-style wire format)."""
    if stop == "refusal":
        return NS(choices=[NS(message=FakeMessage(None, None), finish_reason="content_filter")],
                  usage=NS(prompt_tokens=50, completion_tokens=0))
    content = " ".join(t for kind, t in blocks if kind == "text") or None
    calls = [c for kind, c in blocks if kind == "tool"] or None
    return oa_reply(content, calls)


# ---------- fake OpenAI-style provider ----------

class FakeMessage:
    """Mimics the SDK message: attributes plus model_dump() that keeps extra fields."""
    def __init__(self, content=None, tool_calls=None):
        self.content = content
        self.tool_calls = [NS(id=tc["id"], function=NS(name=tc["function"]["name"],
                                                       arguments=tc["function"]["arguments"]))
                           for tc in (tool_calls or [])] or None
        self._dump = {"role": "assistant", "content": content, "tool_calls": tool_calls}

    def model_dump(self, exclude_none=False):
        d = copy.deepcopy(self._dump)
        return {k: v for k, v in d.items() if v is not None} if exclude_none else d


def oa_reply(content=None, tool_calls=None):
    return NS(choices=[NS(message=FakeMessage(content, tool_calls),
                          finish_reason="tool_calls" if tool_calls else "stop")],
              usage=NS(prompt_tokens=50, completion_tokens=10))


def oa_call(id_, name, args, **extra):
    return {"id": id_, "type": "function", "function": {"name": name, "arguments": json.dumps(args)}, **extra}


class FakeOpenAI:
    def __init__(self, scripted):
        self.scripted, self.requests = list(scripted), []
        self.chat = NS(completions=NS(create=self._create))

    def _create(self, **kwargs):
        self.requests.append(copy.deepcopy(kwargs))
        return self.scripted.pop(0)


def openai_agent(conn, fake, retailer="R003"):
    def new_conv(system, tools=None, role="agent"):
        return OpenAIStyleConversation(system, tools, model="gemini-test", provider="gemini", client=fake)
    return SalesAgent(conn, retailer, new_conv=new_conv)


FakeModel, model_agent = FakeOpenAI, openai_agent


# ---------- the agent loop ----------

def test_tools_are_run_and_results_sent_back(conn):
    fake = FakeModel([
        reply(tool("t1", "verify_identity", confirmed=True, note="owner"),
              tool("t2", "get_call_brief"), stop="tool_use"),
        reply(text("Namaste ji! Parachute 500 ml pichhli baar 6 liye the, is baar bhi bhej doon?")),
    ])
    a = model_agent(conn, fake)
    turn = a.respond("Haan ji, Friends Provisions, boliye")

    assert turn.reply.startswith("Namaste ji!")
    assert [e.name for e in turn.tool_events] == ["verify_identity", "get_call_brief"]
    assert a.session.identity == "verified"
    results = [m for m in fake.requests[1]["messages"] if m["role"] == "tool"]   # matched by id
    assert [r["tool_call_id"] for r in results] == ["t1", "t2"]
    assert all(json.loads(r["content"])["ok"] for r in results)


def test_refused_tool_is_reported_to_the_model_as_an_error(conn):
    fake = FakeModel([
        reply(tool("t1", "set_item", sku_id="P001", quantity=5, unit="piece"), stop="tool_use"),
        reply(text("Pehle confirm kar loon, kya main Friends Provisions se baat kar rahi hoon?")),
    ])
    a = model_agent(conn, fake)
    a.respond("Parachute bhej do 5")
    result = json.loads(fake.requests[1]["messages"][-1]["content"])
    assert result["ok"] is False and "Identity not confirmed" in result["error"]
    assert a.session.lines == {}


def test_request_is_shaped_as_intended(conn):
    fake = FakeModel([reply(text("Namaste ji"))])
    model_agent(conn, fake).respond("Hello?")
    req = fake.requests[0]
    assert req["model"] == "gemini-test" and len(req["tools"]) == len(TOOLS)
    assert req["messages"][0]["role"] == "system" and "Friends Provisions" in req["messages"][0]["content"]


def test_system_prompt_holds_no_purchase_history(conn):
    a = model_agent(conn, FakeModel([]))
    text_ = " ".join(build_system(conn, a.session.profile))
    assert "last_order" not in text_ and "suggested_qty" not in text_


def test_model_refusal_escalates_and_replies_politely(conn):
    a = model_agent(conn, FakeModel([reply(stop="refusal")]))
    turn = a.respond("...")
    assert "colleague" in turn.reply and a.session.escalated


def test_runaway_tool_loop_is_capped(conn, monkeypatch):
    monkeypatch.setattr(agent_module, "MAX_TOOL_ROUNDS", 3)
    fake = FakeModel([reply(tool(f"t{i}", "check_stock", sku_id="P001"), stop="tool_use") for i in range(3)])
    turn = model_agent(conn, fake).respond("stock?")
    assert len(fake.requests) == 3 and "colleague" in turn.reply


def test_openai_style_tool_calls_round_trip(conn):
    signature = {"extra_content": {"google": {"thought_signature": "SIG123"}}}
    fake = FakeOpenAI([
        oa_reply(tool_calls=[oa_call("c1", "verify_identity", {"confirmed": True, "note": "owner"}, **signature)]),
        oa_reply("Namaste ji, Asha bol rahi hoon Marico se."),
    ])
    a = openai_agent(conn, fake)
    turn = a.respond("Haan ji, Friends Provisions")
    assert turn.reply.startswith("Namaste ji") and a.session.identity == "verified"

    second = fake.requests[1]["messages"]
    assert second[0]["role"] == "system" and "Friends Provisions" in second[0]["content"]
    # The assistant turn is sent back exactly, hidden thought signature included.
    assistant = second[-2]
    assert assistant["tool_calls"][0]["extra_content"] == signature["extra_content"]
    assert second[-1] == {"role": "tool", "tool_call_id": "c1",
                          "content": second[-1]["content"]} and '"ok": true' in second[-1]["content"]
    assert fake.requests[0]["tool_choice"] == "auto"


def test_openai_style_tools_drop_keywords_some_providers_reject():
    tools = to_openai_tools(TOOLS)
    assert len(tools) == len(TOOLS)
    dumped = json.dumps(tools)
    assert "additionalProperties" not in dumped and '"strict"' not in dumped
    set_item = next(t for t in tools if t["function"]["name"] == "set_item")
    assert "unit" in set_item["function"]["parameters"]["properties"]


def test_openai_style_bad_json_arguments_are_reported_not_crashed(conn):
    bad = {"id": "c1", "type": "function", "function": {"name": "check_stock", "arguments": "{sku_id: P001"}}
    fake = FakeOpenAI([oa_reply(tool_calls=[bad]), oa_reply("Ek baar phir bataiye?")])
    a = openai_agent(conn, fake)
    turn = a.respond("stock?")
    assert not turn.tool_events[0].result["ok"]
    assert "not valid JSON" in fake.requests[1]["messages"][-1]["content"]


def test_openai_style_missing_tool_call_id_is_filled_in(conn):
    no_id = oa_call("", "check_stock", {"sku_id": "P001"})
    fake = FakeOpenAI([oa_reply(tool_calls=[no_id]), oa_reply("Haan ji, stock hai.")])
    openai_agent(conn, fake).respond("stock?")
    msgs = fake.requests[1]["messages"]
    assert msgs[-2]["tool_calls"][0]["id"] == msgs[-1]["tool_call_id"] != ""


def test_openai_style_sloppy_argument_types_still_work(conn):
    fake = FakeOpenAI([
        oa_reply(tool_calls=[oa_call("c1", "verify_identity", {"confirmed": "true"})]),          # string, note missing
        oa_reply(tool_calls=[oa_call("c2", "set_item", {"sku_id": "P001", "quantity": "10", "unit": "piece"})]),
        oa_reply("Theek hai ji, 10 Parachute."),
    ])
    a = openai_agent(conn, fake)
    a.respond("Haan ji, 10 Parachute 500 ml")
    assert a.session.identity == "verified" and a.session.lines == {"P001": 10}


def test_unclear_marker_blocks_adding_items_that_turn(conn):
    fake = FakeModel([
        reply(tool("t1", "verify_identity", confirmed=True, note=""), stop="tool_use"),
        reply(text("Namaste ji")),
        reply(tool("t2", "set_item", sku_id="P001", quantity=10, unit="piece"), stop="tool_use"),
        reply(text("Maaf kijiye, phir se bataiye?")),
    ])
    a = model_agent(conn, fake)
    a.respond("Haan ji")
    turn = a.respond("haan woh... para... [unclear] ...das...")
    assert not turn.tool_events[0].result["ok"] and a.session.lines == {}


def test_low_confidence_speech_is_marked_unclear_for_the_model(conn):
    """The voice layer's confidence flag must reach the model, not only the tools."""
    fake = FakeModel([
        reply(tool("t1", "verify_identity", confirmed=True, note=""), stop="tool_use"),
        reply(text("Namaste ji")),
        reply(text("Maaf kijiye, phir se bataiye?")),
    ])
    a = model_agent(conn, fake)
    a.respond("Haan ji")
    a.respond("para... das bottle", unclear=True)
    assert fake.requests[-1]["messages"][-1]["content"] == "para... das bottle [unclear]"
    assert a.session.transcript[-2]["text"] == "para... das bottle"     # the record keeps what was heard


# ---------- rate limits and silence ----------

class RateLimitError(Exception):
    def __init__(self, body):
        super().__init__("429")
        self.body = body


def test_per_minute_limit_is_waited_out(monkeypatch):
    from app import llm
    waits = []
    monkeypatch.setattr(llm.time, "sleep", waits.append)
    calls = iter([RateLimitError([{"error": {"details": [{"quotaId": "PerMinute"}, {"retryDelay": "23s"}]}}]), "done"])

    def create(**kwargs):
        item = next(calls)
        if isinstance(item, Exception):
            raise item
        return item
    assert llm._call_with_wait(create) == "done"
    assert waits == [24]


def test_daily_limit_is_raised_immediately(monkeypatch):
    from app import llm
    monkeypatch.setattr(llm.time, "sleep", lambda s: pytest.fail("should not wait on a daily limit"))

    def create(**kwargs):
        raise RateLimitError([{"error": {"details": [{"quotaId": "GenerateRequestsPerDayPerProjectPerModel"}]}}])
    with pytest.raises(RateLimitError):
        llm._call_with_wait(create)


def test_agent_never_stays_silent(conn):
    fake = FakeOpenAI([
        oa_reply(tool_calls=[oa_call("c1", "check_stock", {"sku_id": "P001"})]),
        oa_reply(""),                                   # used a tool, then said nothing
        oa_reply("Ji, Parachute 500 ml stock mein hai."),
    ])
    turn = openai_agent(conn, fake).respond("Parachute hai?")
    assert turn.reply == "Ji, Parachute 500 ml stock mein hai."
    assert "System instruction" in fake.requests[2]["messages"][-1]["content"]


def test_sarvam_provider_is_configured(monkeypatch):
    monkeypatch.setenv("SARVAM_API_KEY", "test-key")
    conv = OpenAIStyleConversation(["hi"], None, model="sarvam-105b", provider="sarvam")
    assert "api.sarvam.ai" in str(conv.client.base_url)
    assert conv.client.default_headers["api-subscription-key"] == "test-key"


def test_private_thinking_is_never_spoken(conn):
    fake = FakeModel([reply(text("<think>retailer wants oil, check stock</think>Namaste ji!"))])
    turn = model_agent(conn, fake).respond("Hello?")
    assert turn.reply == "Namaste ji!"


def test_only_the_final_answer_is_spoken_not_the_narration(conn):
    fake = FakeModel([
        reply(text("Ek minute, main check karti hoon."), tool("t1", "verify_identity", confirmed=True, note="")),
        reply(text("Namaste ji, Asha bol rahi hoon Marico se.")),
    ])
    assert model_agent(conn, fake).respond("Haan ji").reply == "Namaste ji, Asha bol rahi hoon Marico se."


def test_reply_keeps_what_matters_and_drops_repeats_and_filler():
    from app.agent import clean_reply
    assert clean_reply(["10 piece likh liya ji. Ek minute, main check karti hoon.",
                        "10 piece Parachute 500 ml likh liya ji. Livon Serum bhi chahiye?"]) == \
        "10 piece Parachute 500 ml likh liya ji. Livon Serum bhi chahiye?"
    # an apology said before a tool call is not lost
    assert clean_reply(["Bahut afsos hua ji, maine complaint note kar li hai.", "Dhanyavaad ji."]) == \
        "Bahut afsos hua ji, maine complaint note kar li hai. Dhanyavaad ji."
