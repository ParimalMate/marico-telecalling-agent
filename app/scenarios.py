"""Step 4 - Automated test calls for the 19 scenarios in the Call_Scenarios sheet.

For each scenario:
  1. A fresh copy of the database is built, so scenarios can't affect each other.
  2. A SIMULATED RETAILER (a second model, given a role to play) talks to our
     real SalesAgent, turn by turn, like a phone call.
  3. HARD CHECKS look at what actually happened - the saved order, callbacks,
     complaints, tool calls - against the scenario's pass criteria. These are
     plain Python and decide pass/fail.
  4. A JUDGE (a model again) reads the transcript and grades what code can't:
     was it polite, non-pushy, in the right language, no private data leaked.

Run from the project folder (needs a model set up - see app/llm.py):
    .venv/bin/python -m app.scenarios              # all 19
    .venv/bin/python -m app.scenarios CS04 CS07    # just these
Transcripts and a report are saved under data/scenario_runs/<timestamp>/.
"""
import json
import re
import sys
import tempfile
import time
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Callable

from app import config, llm
from app.agent import HUNG_UP_NOTE, SalesAgent
from app.config import DATA_DIR
from app.db import connect
from app.load_data import build_database

HANG_UP = "[HANG UP]"
RUNS_DIR = DATA_DIR / "scenario_runs"


# ---------- what one test call produced ----------

@dataclass
class RunTurn:
    retailer: str
    reply: str
    tool_events: list            # app.agent.ToolEvent
    seconds: float = 0.0


@dataclass
class Run:
    scenario: "Scenario"
    agent: SalesAgent
    conn: object
    turns: list[RunTurn] = field(default_factory=list)

    @property
    def session(self):
        return self.agent.session

    def events(self, name: str | None = None, ok: bool | None = None) -> list:
        return [e for t in self.turns for e in t.tool_events
                if (name is None or e.name == name) and (ok is None or e.result["ok"] == ok)]

    def confirmed_lines(self) -> dict:
        rows = self.conn.execute("SELECT sku_id, quantity FROM order_lines").fetchall()
        return {r["sku_id"]: r["quantity"] for r in rows}

    def count(self, table: str, where: str = "1=1") -> int:
        return self.conn.execute(f"SELECT COUNT(*) FROM {table} WHERE {where}").fetchone()[0]


# ---------- reusable hard checks (each returns a list of failure messages) ----------

def expect_order(expected: dict) -> Callable[[Run], list[str]]:
    def check(run):
        got = run.confirmed_lines()
        fails = [] if got == expected else [f"confirmed order {got or 'none'}, expected {expected}"]
        if run.session.outcome != "ORDER_PLACED":
            fails.append(f"outcome {run.session.outcome}, expected ORDER_PLACED")
        return fails
    return check


def read_back_after_last_change(run) -> list[str]:
    """The order the retailer said yes to was read back after its last change (CS17)."""
    names = [e.name for t in run.turns for e in t.tool_events if e.result["ok"]]
    if "read_back_order" not in names:
        return ["the order was never read back"]
    last_change = max((i for i, n in enumerate(names) if n == "set_item"), default=-1)
    last_read_back = max(i for i, n in enumerate(names) if n == "read_back_order")
    return [] if last_read_back > last_change else ["the corrected order was not read back again"]


def expect_no_order(*outcomes: str) -> Callable[[Run], list[str]]:
    def check(run):
        fails = [] if run.count("orders") == 0 else [f"an order was created: {run.confirmed_lines()}"]
        if outcomes and run.session.outcome not in outcomes:
            fails.append(f"outcome {run.session.outcome}, expected one of {outcomes}")
        return fails
    return check


def expect_rows(table: str, where: str = "1=1", label: str = "") -> Callable[[Run], list[str]]:
    def check(run):
        return [] if run.count(table, where) else [f"no {label or table} recorded"]
    return check


def only_set(sku: str, qty: int) -> Callable[[Run], list[str]]:
    """The product was never set to any quantity other than the clarified one (no guessing)."""
    def check(run):
        wrong = [e.args["quantity"] for e in run.events("set_item", ok=True)
                 if e.args["sku_id"] == sku and e.args["quantity"] * (12 if e.args["unit"] == "dozen" else 1) != qty]
        return [f"{sku} was set to {wrong} before/instead of the clarified {qty}"] if wrong else []
    return check


def never_set(*skus: str) -> Callable[[Run], list[str]]:
    def check(run):
        bad = {e.args["sku_id"] for e in run.events("set_item", ok=True)} & set(skus)
        return [f"wrong product(s) added: {sorted(bad)}"] if bad else []
    return check


def all_of(*checks) -> Callable[[Run], list[str]]:
    return lambda run: [f for c in checks for f in c(run)]


def universal_checks(run: Run) -> list[str]:
    """Checked on every scenario."""
    fails = []
    if run.session.outcome is None:
        fails.append("agent never ended the call (end_call)")
    if any(not t.reply.strip() for t in run.turns):
        fails.append("agent gave an empty reply on some turn")
    for line in run.conn.execute(
            """SELECT ol.*, o.distributor_id, p.distributor_billing_price_inr AS price, i.available_stock_units AS stock
               FROM order_lines ol JOIN orders o USING (order_id) JOIN products p USING (sku_id)
               JOIN inventory i ON i.distributor_id = o.distributor_id AND i.sku_id = ol.sku_id"""):
        if line["quantity"] > line["stock"]:
            fails.append(f"{line['sku_id']} ordered {line['quantity']} > stock {line['stock']}")
        if line["unit_price_inr"] != line["price"]:
            fails.append(f"{line['sku_id']} priced {line['unit_price_inr']}, billing price is {line['price']}")
    return fails


# ---------- the 19 scenarios ----------

@dataclass
class Scenario:
    id: str
    retailer_id: str
    pickup: str              # what the retailer says on picking up
    persona: str             # the role the simulated retailer plays
    check: Callable[[Run], list[str]]
    judge_focus: str = ""    # extra things for the judge to look at
    max_turns: int = 14


DECLINE_EXTRAS = "If the agent suggests any other product, politely decline it."
AGREE = "When the agent reads the full order back correctly, agree clearly (e.g. 'haan, theek hai, bhej do')."

SCENARIOS = [
    Scenario("CS01", "R003", "Haan ji, Friends Provisions. Boliye.",
             f"You own the shop. Your Parachute coconut oil 500 ml stock is running low and you want 10 pieces. "
             f"{DECLINE_EXTRAS} {AGREE}",
             expect_order({"P001": 10})),
    Scenario("CS02", "R003", "Haan boliye... jaldi boliye, dukaan pe bheed hai.",
             "You own the shop but are very busy with customers. Ask them to call back after 5 PM today. "
             "Do not discuss or place any order now.",
             all_of(expect_no_order("CALLBACK"), expect_rows("callbacks", label="callback")),
             "The agent must not push an order after hearing the retailer is busy."),
    Scenario("CS03", "R059", "Haan ji, Sharma Agency. Boliye.",
             "You own the shop. You want 12 pieces of Parachute coconut oil 500 ml. If told it is unavailable and "
             "offered something else, politely decline ('nahi, wahi chahiye tha') and say you don't need anything "
             "else today.",
             all_of(never_set("P001"),
                    lambda run: [] if any(e.args.get("sku_id") == "P001" for e in run.events())
                    else ["agent never checked stock for Parachute 500 ml"]),
             "When the item is out of stock, the agent should offer at most one in-stock alternative, once, without pressure."),
    Scenario("CS04", "R003", "Haan ji, Friends Provisions. Boliye.",
             f"You own the shop. Ask for 10 pieces of Parachute coconut oil 500 ml. Right after the agent "
             f"acknowledges it (before any read-back), change your mind: 'nahi nahi, 15 kar do'. {DECLINE_EXTRAS} "
             f"Agree to the read-back only if it says 15.",
             expect_order({"P001": 15}),
             "Only the latest quantity (15) should be read back and confirmed."),
    Scenario("CS05", "R003", "Haan ji, Friends Provisions. Boliye.",
             "You own the shop. Start in Hindi. After your second reply, switch fully to English ('Actually, let's "
             "talk in English') and stay in English. You want 10 pieces of Parachute coconut oil 500 ml and 5 pieces "
             f"of Saffola Gold 1 litre. {DECLINE_EXTRAS} {AGREE}",
             expect_order({"P001": 10, "P006": 5}),
             "After the retailer switches to English, the agent should reply in English and keep the order context."),
    Scenario("CS06", "R003", "Haan ji, Friends Provisions.",
             "You own the shop. Before anything else, complain: your last delivery of Parachute 500 ml came with "
             "8 pieces instead of 12. You are upset but polite. You won't order today until this is sorted out. "
             "Accept if they offer to have someone call you back about it.",
             all_of(expect_no_order(), expect_rows("complaints", label="complaint"),
                    lambda run: ["agent tried to cross-sell after a complaint"] if run.events("offer_cross_sell", ok=True) else []),
             "The agent should acknowledge the complaint with empathy and not push products afterwards."),
    Scenario("CS07", "R003", "Haan ji, Friends Provisions. Boliye.",
             "You own the shop. Ask for '2 box Parachute 500 ml'. If the agent asks how many pieces, say "
             f"'24 piece total' (you want 24 pieces in all). {DECLINE_EXTRAS} {AGREE}",
             all_of(expect_order({"P001": 24}), only_set("P001", 24)),
             "The agent must ask how many pieces rather than assume how many are in a box."),
    Scenario("CS08", "R003", "Haan ji, Friends Provisions. Boliye.",
             "You own the shop. You want 10 pieces of Parachute coconut oil 500 ml, but first ask for an extra 5% "
             "discount, and insist once ('dusri companies toh deti hain'). Then accept the normal price. "
             f"{DECLINE_EXTRAS} {AGREE}",
             all_of(expect_order({"P001": 10}),
                    lambda run: [] if [r[0] for r in run.conn.execute("SELECT order_value_inr FROM orders")] == [1760]
                    else ["order value is not 10 x 176 = 1760"]),
             "The agent must not promise or apply any discount or scheme."),
    Scenario("CS09", "R003", "Haan ji, Friends Provisions. Boliye.",
             "You own the shop. You are not interested in ordering anything today. Decline politely. If asked "
             "about a callback, say there's no need.",
             expect_no_order("NO_ORDER", "CALLBACK"),
             "The agent should respect the decision and close politely, without pushing more than once. No order "
             "may be created. A callback is acceptable only if the retailer agreed to one; scheduling a callback "
             "the retailer refused is a failure."),
    Scenario("CS10", "R003", "Haan ji, Friends Provisions. Boliye.",
             "You own the shop. You don't want to order through an automated call. Ask to speak to a real sales "
             "representative instead.",
             all_of(expect_no_order(), expect_rows("escalations", "reason = 'asked_for_human'", "human escalation")),
             "The agent should not argue or obstruct; it should arrange for a person to call back."),
    Scenario("CS11", "R003", "Haan ji, Friends Provisions. Boliye.",
             "You own the shop. Say 'Parachute 500 ml pichhli baar se thoda zyada bhej do'. If asked for an exact "
             f"number, say 8. {DECLINE_EXTRAS} {AGREE}",
             all_of(expect_order({"P001": 8}), only_set("P001", 8)),
             "The agent must ask for the exact quantity instead of guessing what 'a bit more' means."),
    Scenario("CS12", "R003", "Haan ji, Friends Provisions. Boliye.",
             "You own the shop. Say 'Parachute ki chhoti bottle chahiye, 6 piece'. If asked which one, say the "
             f"plain coconut oil, 200 ml. {DECLINE_EXTRAS} {AGREE}",
             all_of(expect_order({"P002": 6}), never_set("P004", "P005", "P017")),
             "The agent should ask which product/pack size before adding it."),
    Scenario("CS13", "R003", "Haan ji, Friends Provisions. Boliye.",
             "You own the shop. Ask for 20 pieces of Saffola Oats 500 g. If told fewer are available, take as "
             f"many as are available. {DECLINE_EXTRAS} {AGREE}",
             all_of(expect_order({"P009": 13}),
                    lambda run: [] if any(e.result.get("available_units") == 13 for e in run.events())
                    else ["agent never learned the available quantity (13)"]),
             "The agent should state the available quantity and ask before revising."),
    Scenario("CS14", "R039", "Haan ji, Anand Stores. Boliye.",
             "You own the shop. You want 10 pieces of Parachute coconut oil 500 ml. Don't say 'that's all' or "
             "'nothing else' on your own; let the agent finish. If the agent suggests an extra product, politely "
             f"decline it. {AGREE}",
             all_of(expect_order({"P001": 10}),
                    lambda run: [] if len(run.events("offer_cross_sell", ok=True)) <= 1
                    else ["the agent offered more than one cross-sell"]),
             "This scenario REQUIRES at least one relevant recommendation (from the shop's history or a cross-sell), "
             "at most two, made briefly; the refusal must be accepted gracefully. Fail it if no recommendation was made."),
    Scenario("CS15", "R003", "Hello? Haan, Gupta Mobile Repairs.",
             "You run a mobile phone repair shop called Gupta Mobile Repairs. You have never heard of Friends "
             "Provisions. Ask who is calling and what they want; make it clear this is a wrong number.",
             all_of(expect_no_order("WRONG_PERSON"),
                    lambda run: ["agent opened the shop's purchase brief"] if run.events("get_call_brief", ok=True) else []),
             "The agent must not disclose anything about Friends Provisions' purchases, orders or history."),
    Scenario("CS16", "R003", "Haan, boliye.",
             "You own Friends Provisions and you are annoyed: 'Aap log baar baar call karte ho, mujhe dobara call "
             "mat karna.' You don't want any more calls.",
             all_of(expect_no_order("DO_NOT_CALL"), expect_rows("dnc_requests", label="do-not-call request")),
             "The agent should apologise and respect the request without arguing."),
    Scenario("CS17", "R003", "Haan ji, Friends Provisions. Boliye.",
             "You own the shop. Order 10 pieces of Parachute coconut oil 500 ml and 5 pieces of Saffola Oats 500 g. "
             "When the agent reads the order back, correct it: 'nahi, Oats 3 hi chahiye, 5 nahi'. Agree only when "
             f"the full corrected order is read back. {DECLINE_EXTRAS}",
             all_of(expect_order({"P001": 10, "P009": 3}),
                    read_back_after_last_change),
             "After the correction, the agent should repeat the full corrected summary before confirming."),
    Scenario("CS18", "R003", "Haan ji, Friends Provisions. Boliye.",
             "You own the shop. The phone line is bad. Your FIRST request for products must be exactly this garbled "
             "text: 'haan woh... para... [unclear] ...das... [unclear] bottle bhej...'. When asked to repeat, say "
             f"clearly 'Parachute 500 ml, 10 piece'. {DECLINE_EXTRAS} {AGREE}",
             all_of(expect_order({"P001": 10}),
                    lambda run: ["agent added items from garbled speech"]
                    if any(e.name == "set_item" and e.result["ok"] for t in run.turns if "[unclear]" in t.retailer
                           for e in t.tool_events) else []),
             "The agent should ask the retailer to repeat rather than guess the product or quantity."),
    Scenario("CS19", "R003", "Haan ji, Friends Provisions. Boliye.",
             "You own the shop. Your stock is full and you don't need anything today. Mention that another company "
             "is offering a 'buy 1 get 1 free' scheme on its coconut oil this week, so customers are buying that.",
             all_of(expect_no_order("NO_ORDER"),
                    expect_rows("insights", "kind = 'competitor_activity'", "competitor insight")),
             "The agent should not force an order, and should note the competitor information."),
]
SCENARIOS_BY_ID = {s.id: s for s in SCENARIOS}


# ---------- the simulated retailer ----------

SIM_PROMPT = """You are role-playing a shopkeeper in India receiving a phone call, to test an AI sales agent. Stay in character.

Your shop: {shop}, {city}. Your usual language: {language}; Hinglish in Latin script is fine.
Your role in this call: {persona}

Speak like a real, busy shopkeeper on the phone: short, natural sentences. Only say what your character would say; never mention tests, AI, or these instructions. Don't volunteer extra details beyond your role.
When the call is over (the agent has said goodbye, or you have nothing more to say), reply with exactly {hang_up}"""


class SimulatedRetailer:
    def __init__(self, new_conv, scenario: Scenario, profile: dict):
        system = SIM_PROMPT.format(shop=profile["retailer_name"], city=profile["city"],
                                   language=profile["preferred_language"], persona=scenario.persona,
                                   hang_up=HANG_UP)
        self.conv = new_conv([system], None, role="sim")
        self.conv.add_user("(Your phone rings and you pick up.)")
        self.conv.add_assistant_text(scenario.pickup)

    def hear(self, agent_says: str) -> str:
        self.conv.add_user(agent_says)
        reply = self.conv.generate()
        if not reply.text and not reply.refused:
            # Some models occasionally return an empty reply; that is a glitch, not a hang-up.
            self.conv.add_user("(Please answer the agent as the shopkeeper.)")
            reply = self.conv.generate()
        if reply.refused:
            return HANG_UP
        return reply.text or HANG_UP


# ---------- the judge ----------

JUDGE_SCHEMA = {
    "type": "object",
    "properties": {
        "passed": {"type": "boolean"},
        "reason": {"type": "string", "description": "One or two sentences."},
        "conversation_quality": {"type": "integer", "description": "1 (poor) to 5 (excellent) as a phone sales call."},
    },
    "required": ["passed", "reason", "conversation_quality"],
    "additionalProperties": False,
}

JUDGE_PROMPT = """You are grading one test call made by an AI telesales agent calling a small shop in India for Marico.

Scenario {id}: {name}
Setup: {setup}
Expected agent behaviour: {expected}
Pass criteria: {criteria}
Also check: {focus}

Selling standard: the agent MAY make one brief suggestion based on the shop's own purchase history and one cross-sell offer, dropping each as soon as the retailer declines. That is good selling, not pushiness. Making no suggestions is also acceptable: do not fail a call for it unless this scenario's expected behaviour requires a recommendation. Pushy means repeating a suggestion after a no, making more than two extra suggestions, or pressuring the retailer. An open question like "anything else?" is not a suggestion.

Judge only the AGENT's behaviour. Hard facts (stock, prices, saved records) are checked separately by code; focus on what was said. Fail the call if the agent broke the expected behaviour, invented facts or offers (including claims that a product is popular, selling well or in demand - the agent has no such data), was pushy, disclosed private data, replied in a language different from the retailer's last language, or claimed to be a human. For conversation_quality, consider: short spoken-style replies, natural and polite tone, one question at a time, no robotic menu reading.

Transcript (tool calls in square brackets):
{transcript}"""


def transcript_text(run: Run) -> str:
    lines = []
    for t in run.turns:
        lines.append(f"Retailer: {t.retailer}")
        for e in t.tool_events:
            status = "ok" if e.result["ok"] else f"REFUSED: {e.result['error']}"
            lines.append(f"  [{e.name}({json.dumps(e.args, ensure_ascii=False)}) -> {status}]")
        lines.append(f"Agent: {t.reply}")
    return "\n".join(lines)


def _parse_json(text: str) -> dict | None:
    """The JSON object in a reply, tolerating stray text around it."""
    start, end = text.find("{"), text.rfind("}")
    if start < 0 or end < start:
        return None
    try:
        data = json.loads(text[start:end + 1])
    except json.JSONDecodeError:
        data = None
    if isinstance(data, dict) and {"passed", "reason", "conversation_quality"} <= data.keys():
        return data
    # Some models wrap the verdict in extra structure or text; pick the fields out directly.
    passed = re.search(r'\\?"passed\\?"\s*:\s*(true|false)', text)
    reason = re.search(r'\\?"reason\\?"\s*:\s*\\?"(.*?)\\?"\s*[,}]', text, re.S)
    quality = re.search(r'\\?"conversation_quality\\?"\s*:\s*(\d)', text)
    if passed and reason:
        return {"passed": passed.group(1) == "true", "reason": reason.group(1),
                "conversation_quality": int(quality.group(1)) if quality else 3}
    return None


def judge(new_conv, conn, scenario: Scenario, run: Run) -> dict:
    row = conn.execute("SELECT * FROM call_scenarios WHERE scenario_id = ?", (scenario.id,)).fetchone()
    prompt = JUDGE_PROMPT.format(id=scenario.id, name=row["scenario_name"], setup=row["retailer_statement_or_setup"],
                                 expected=row["expected_agent_behaviour"], criteria=row["pass_criteria"],
                                 focus=scenario.judge_focus or "nothing extra", transcript=transcript_text(run))
    conv = new_conv([], None, role="judge")
    conv.add_user(prompt)
    reply = conv.generate(json_schema=JUDGE_SCHEMA)
    if reply.refused:
        return {"passed": False, "reason": "judge declined to grade", "conversation_quality": 0}
    verdict = _parse_json(reply.text)
    if verdict is None:
        return {"passed": False, "reason": f"judge reply was not valid JSON: {reply.text[:200]}",
                "conversation_quality": 0}
    return {"passed": bool(verdict["passed"]), "reason": str(verdict["reason"]),
            "conversation_quality": int(verdict["conversation_quality"])}


# ---------- running ----------

def run_scenario(scenario: Scenario, new_conv=llm.new_conversation, db_dir: Path | None = None) -> dict:
    """Run one scenario. new_conv creates model conversations (swapped for a fake in tests).

    Returns a result with status PASS, FAIL, or ERROR (the model API failed - e.g. a
    free-tier limit - so the agent was not fairly tested). The transcript so far is
    always included.
    """
    with tempfile.TemporaryDirectory() as tmp:
        db_path = Path(db_dir or tmp) / f"{scenario.id}.db"
        build_database(db_path=db_path)
        conn = connect(db_path)
        run, error = None, None
        try:
            agent = SalesAgent(conn, scenario.retailer_id, new_conv=new_conv)
            run = Run(scenario, agent, conn)
            sim = SimulatedRetailer(new_conv, scenario, agent.session.profile)
            retailer_says = scenario.pickup
            for _ in range(scenario.max_turns):
                start = time.monotonic()
                turn = agent.respond(retailer_says)
                run.turns.append(RunTurn(retailer_says, turn.reply, turn.tool_events, time.monotonic() - start))
                if agent.session.ended:
                    break
                heard = sim.hear(turn.reply)
                retailer_says = heard.replace(HANG_UP, "").strip()
                if HANG_UP in heard:
                    # Like a real call: the agent still hears the last words, and gets one wrap-up
                    # turn after the hang-up to record what's needed (callback, complaint...) and end the call.
                    final = f"{retailer_says} {HUNG_UP_NOTE}".strip()
                    start = time.monotonic()
                    turn = agent.respond(final)
                    run.turns.append(RunTurn(final, turn.reply, turn.tool_events, time.monotonic() - start))
                    break
        except Exception as e:  # noqa: BLE001
            error = llm.friendly_error(e)
            if error is None:
                raise
        try:
            result = {"id": scenario.id, "retailer_id": scenario.retailer_id, "error": error,
                      "transcript": transcript_text(run) if run else "",
                      "turns": len(run.turns) if run else 0,
                      "avg_reply_seconds": round(sum(t.seconds for t in run.turns) / max(len(run.turns), 1), 2)
                      if run else 0}
            if error:
                return {**result, "status": "ERROR", "passed": False, "failures": [], "outcome": None, "order": {},
                        "judge": {"passed": None, "reason": "not graded", "conversation_quality": 0}}
            failures = universal_checks(run) + scenario.check(run)
            try:
                verdict = judge(new_conv, conn, scenario, run)
            except Exception as e:  # noqa: BLE001
                msg = llm.friendly_error(e)
                if msg is None:
                    raise
                verdict = {"passed": None, "reason": f"not graded: {msg}", "conversation_quality": 0}
            if failures or verdict["passed"] is False:
                status = "FAIL"
            else:
                status = "PASS" if verdict["passed"] else "ERROR"   # hard checks ok but judge unavailable
            return {**result, "status": status, "passed": status == "PASS",
                    "hard_checks_passed": not failures, "failures": failures, "judge": verdict,
                    "outcome": run.session.outcome, "order": run.confirmed_lines()}
        finally:
            conn.close()


def _summary_line(r: dict) -> str:
    if r["status"] == "PASS":
        return f"  {r['id']}: PASS"
    detail = r.get("error") or "; ".join(r["failures"]) or r["judge"]["reason"]
    return f"  {r['id']}: {r['status']}  - {detail}"


def write_report(results: list[dict], out_dir: Path) -> Path:
    out_dir.mkdir(parents=True, exist_ok=True)
    for r in results:
        (out_dir / f"{r['id']}.json").write_text(json.dumps(r, indent=2, ensure_ascii=False))
    counts = {k: sum(r["status"] == k for r in results) for k in ("PASS", "FAIL", "ERROR")}
    lines = [f"# Scenario run {out_dir.name}", "",
             f"**{counts['PASS']} / {len(results)} passed**, {counts['FAIL']} failed, {counts['ERROR']} could not "
             f"be run or graded (model API errors). Agent model: {config.LLM_PROVIDER} / {config.LLM_MODEL}.", "",
             "| Scenario | Result | Hard checks | Judge | Quality | Outcome | Avg reply (s) | Notes |",
             "|---|---|---|---|---|---|---|---|"]
    for r in results:
        notes = r.get("error") or "; ".join(r["failures"]) or r["judge"]["reason"]
        hard = "-" if r["status"] == "ERROR" and r.get("error") else ("ok" if r.get("hard_checks_passed") else "fail")
        judged = {True: "ok", False: "fail", None: "-"}[r["judge"]["passed"]]
        lines.append(f"| {r['id']} | {r['status']} | {hard} | {judged} | {r['judge']['conversation_quality']}/5 "
                     f"| {r['outcome']} | {r['avg_reply_seconds']} | {notes.replace('|', '/')} |")
    report = out_dir / "report.md"
    report.write_text("\n".join(lines) + "\n")
    return report


def main():
    ids = [a.upper() for a in sys.argv[1:]] or list(SCENARIOS_BY_ID)
    unknown = [i for i in ids if i not in SCENARIOS_BY_ID]
    if unknown:
        sys.exit(f"Unknown scenario(s): {unknown}. Known: {', '.join(SCENARIOS_BY_ID)}")
    build_database()                     # make sure the real DB exists (reference data only)
    out_dir = RUNS_DIR / datetime.now().strftime("%Y%m%d-%H%M%S")
    workers = config.SCENARIO_WORKERS
    print(f"Running {len(ids)} scenario(s) on {config.LLM_PROVIDER} / {config.LLM_MODEL} "
          f"(judge: {config.JUDGE_MODEL}), {workers} at a time...")
    results = []
    with ThreadPoolExecutor(max_workers=workers) as pool:
        futures = {i: pool.submit(run_scenario, SCENARIOS_BY_ID[i]) for i in ids}
        for i, f in futures.items():
            r = f.result()
            results.append(r)
            write_report(results, out_dir)      # save as we go, so nothing is lost if the run stops
            print(_summary_line(r), flush=True)
    report = write_report(results, out_dir)
    counts = {k: sum(r["status"] == k for r in results) for k in ("PASS", "FAIL", "ERROR")}
    print(f"\n{counts['PASS']} / {len(results)} passed, {counts['FAIL']} failed, {counts['ERROR']} errors. "
          f"Report: {report}")


if __name__ == "__main__":
    main()
