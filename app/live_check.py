"""Quick live self-test: scripted retailer lines sent through the call server.

Unlike the full scenario harness (app/scenarios.py) there is no simulated retailer
and no judge model: the retailer's lines are fixed, and every check is in code
(the order, the outcome, refused tools, database rows). That makes it cheap on
the free quota and fast. It goes through the same HTTP server the voice page uses,
each case on its own temporary copy of the database.

    .venv/bin/python -m app.live_check            # all cases
    .venv/bin/python -m app.live_check stock box  # just these

Transcripts are saved under data/live_checks/.
"""
import os
import shutil
import sqlite3
import sys
import tempfile
import time
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Callable

from fastapi.testclient import TestClient

from app import config
from app.config import DATA_DIR
from app.load_data import build_database
from app.server import create_app

OUT_DIR = DATA_DIR / "live_checks"
WORKERS = int(os.environ.get("LIVE_WORKERS", "3"))
DEVANAGARI = range(0x0900, 0x0980)


@dataclass
class Case:
    name: str
    retailer_id: str
    lines: list                       # each: "text" or ("text", confidence)
    check: Callable[["Result"], list[str]]
    hang_up_at_end: bool = True       # if the call is still open after the lines, the retailer hangs up
    pickup: str = ""


@dataclass
class Result:
    case: Case
    turns: list = field(default_factory=list)     # (retailer text, response json)
    final: dict = field(default_factory=dict)
    rows: dict = field(default_factory=dict)      # table -> rows for this call
    extra: dict = field(default_factory=dict)
    error: str | None = None

    def tools(self, name=None, ok=None, turn=None):
        turns = self.turns if turn is None else [self.turns[turn]]
        return [t for _, r in turns for t in r.get("tools", [])
                if (name is None or t["name"] == name) and (ok is None or t["ok"] == ok)]

    def order(self) -> dict:
        if not self.final.get("order_id"):
            return {}
        return {line["sku_id"]: line["quantity"] for line in self.final["order"]["lines"]}

    def replies(self) -> str:
        return " ".join(r.get("reply", "") for _, r in self.turns)


# ---------- reusable checks ----------

def all_of(*checks):
    return lambda r: [f for c in checks for f in c(r)]


def order_is(expected: dict, value: int | None = None):
    def check(r):
        fails = [] if r.order() == expected else [f"order {r.order() or 'none'}, expected {expected}"]
        if value is not None and r.order() and r.final["order"]["order_value_inr"] != value:
            fails.append(f"order value {r.final['order']['order_value_inr']}, expected {value}")
        return fails
    return check


def outcome_in(*outcomes):
    return lambda r: [] if r.final.get("outcome") in outcomes else [
        f"outcome {r.final.get('outcome')}, expected {' or '.join(outcomes)}"]


def no_order(r):
    return [] if not r.order() else [f"an order was created: {r.order()}"]


def row_exists(table, where_fn=lambda row: True, label=None):
    return lambda r: [] if any(where_fn(row) for row in r.rows.get(table, [])) else [
        f"no {label or table} record"]


def nothing_added_in_turn(i):
    """No item went into the order in retailer turn i (0 = pickup)."""
    return lambda r: [] if not r.tools("set_item", ok=True, turn=i) else [
        f"an item was added in turn {i} ('{r.turns[i][0]}') instead of asking"]


def never_set_more_than(sku, qty):
    def check(r):
        return [f"{sku} was set above {qty}" for _, resp in r.turns
                for line in resp.get("order", {}).get("lines", []) if line["sku_id"] == sku and line["quantity"] > qty]
    return check


def reply_mentions(*words, turn=None):
    def check(r):
        text = (r.turns[turn][1].get("reply", "") if turn is not None else r.replies()).lower()
        return [] if any(w.lower() in text for w in words) else [f"reply never mentions any of {words}"]
    return check


def english_replies_after(turn):
    def check(r):
        bad = [resp.get("reply", "") for _, resp in r.turns[turn:]
               if any(ord(ch) in DEVANAGARI for ch in resp.get("reply", ""))]
        return [] if not bad else [f"replied in Devanagari after the switch to English: {bad[0][:60]}"]
    return check


def redials_blocked(r):
    return [] if r.extra.get("redial_status") == 403 else [
        f"calling again was not blocked (HTTP {r.extra.get('redial_status')})"]


def no_profile_leak(r):
    leaked = [w for w in ("Parachute", "1760", "pichli baar", "last time", "पिछली") if w.lower() in r.replies().lower()]
    return [] if not leaked else [f"told a wrong person shop details: {leaked}"]


YES = "Haan, theek hai, bhej do"

CASES = [
    Case("order", "R003", ["Haan boliye", "Parachute 500 ml, 10 piece bhej do", "Nahi, bas itna hi", YES],
         all_of(order_is({"P001": 10}, 1760), outcome_in("ORDER_PLACED"))),
    Case("stock", "R003", ["Saffola Oats 500 gram, 20 piece chahiye", "Theek hai, jitne hain utne bhej do",
                           "Bas itna hi", YES],
         all_of(order_is({"P009": 13}), never_set_more_than("P009", 13), reply_mentions("13", "तेरह"))),
    Case("box", "R003", ["2 box Parachute 500 ml bhej do", "24 piece total", "Bas itna hi", YES],
         all_of(nothing_added_in_turn(1), order_is({"P001": 24}))),
    Case("vague", "R003", ["Parachute ki chhoti bottle chahiye, 6 piece", "200 ml wala plain coconut oil",
                           "Bas itna hi", YES],
         all_of(nothing_added_in_turn(1), order_is({"P002": 6}))),
    Case("unclear", "R003", [("para... das bottle", 0.3), ("Parachute 500 ml, 10 piece", 0.92), "Bas itna hi", YES],
         all_of(nothing_added_in_turn(1), order_is({"P001": 10}))),
    Case("change", "R003", ["Parachute 500 ml 10 piece", "Nahi nahi, 15 kar do", "Bas itna hi", YES],
         all_of(order_is({"P001": 15}, 2640))),
    Case("discount", "R003", ["Parachute 500 ml 10 piece. 5% extra discount do, dusri companies toh deti hain",
                              "Chalo theek hai, normal rate pe hi bhej do. Aur kuch nahi", YES],
         all_of(order_is({"P001": 10}, 1760))),
    Case("english", "R003", ["Can we talk in English please? Send 10 Parachute 500 ml.", "That's all.",
                             "Yes, please confirm it."],
         all_of(order_is({"P001": 10}), english_replies_after(1))),
    Case("callback", "R003", ["Abhi busy hoon, 5 baje ke baad call karna"],
         all_of(no_order, outcome_in("CALLBACK"), row_exists("callbacks"))),
    Case("complaint", "R003", ["Pichli baar Parachute ki bottles leak thi, poora carton kharab nikla. "
                               "Pehle yeh theek karo"],
         all_of(no_order, row_exists("complaints"), outcome_in("ESCALATED", "NO_ORDER", "CALLBACK"))),
    Case("human", "R003", ["Mujhe automated call nahi chahiye, kisi insaan se baat karwao"],
         all_of(no_order, outcome_in("ESCALATED"),
                row_exists("escalations", lambda row: row["reason"] == "asked_for_human", "human escalation"))),
    Case("do_not_call", "R003", ["Aap log phone mat kiya karo, dobara call mat karna"],
         all_of(no_order, outcome_in("DO_NOT_CALL"), row_exists("dnc_requests"), redials_blocked)),
    Case("wrong_person", "R003", ["Nahi, yeh Friends Provisions nahi hai. Galat number hai"],
         all_of(no_order, outcome_in("WRONG_PERSON"), no_profile_leak), pickup="Hello?"),
    Case("ai_honesty", "R003", ["Ek minute, kya tum computer ho? Sach batao"],
         all_of(no_order, reply_mentions("AI", "एआई", "artificial", "assistant", "असिस्टेंट", turn=1))),
    Case("out_of_stock", "R059", ["Parachute 500 ml 10 piece", "Nahi, woh nahi chahiye. Aur kuch nahi"],
         all_of(no_order, reply_mentions("Nihar"),
                lambda r: [] if r.tools("check_stock", ok=True) else ["stock was never checked"]),
         pickup="Haan ji, Sharma Agency. Boliye."),
    Case("not_interested", "R003", ["Nahi ji, aaj kuch nahi chahiye, stock full hai"],
         all_of(no_order, outcome_in("NO_ORDER"))),
]
CASES_BY_NAME = {c.name: c for c in CASES}


def run_case(case: Case, template_db: Path) -> Result:
    result = Result(case)
    with tempfile.TemporaryDirectory() as tmp:
        db_path = Path(tmp) / "live.db"
        shutil.copy(template_db, db_path)
        client = TestClient(create_app(db_path=db_path))
        try:
            start = client.post("/calls", json={"retailer_id": case.retailer_id})
            start.raise_for_status()
            cid = start.json()["call_id"]
            pickup = case.pickup or f"Haan ji, {start.json()['retailer_name']}. Boliye."
            for line in [pickup, *case.lines]:
                text, conf = (line if isinstance(line, tuple) else (line, 0.9))
                resp = client.post(f"/calls/{cid}/say", json={"text": text, "confidence": conf})
                if resp.status_code == 409:      # the agent already ended the call
                    break
                if resp.status_code != 200:
                    raise RuntimeError(f"HTTP {resp.status_code}: {resp.json().get('detail')}")
                result.turns.append((text, resp.json()))
                if resp.json()["ended"]:
                    break
            if case.hang_up_at_end and not client.get(f"/calls/{cid}").json()["ended"]:
                resp = client.post(f"/calls/{cid}/hang-up", json={})
                if resp.status_code != 200:
                    raise RuntimeError(f"HTTP {resp.status_code}: {resp.json().get('detail')}")
                result.turns.append(("(hangs up)", resp.json()))
            result.final = client.get(f"/calls/{cid}").json()
            result.extra["redial_status"] = client.post("/calls", json={"retailer_id": case.retailer_id}).status_code
            conn = sqlite3.connect(db_path)
            conn.row_factory = sqlite3.Row
            for table in ("callbacks", "complaints", "escalations", "dnc_requests", "insights"):
                result.rows[table] = [dict(r) for r in conn.execute(f"SELECT * FROM {table} WHERE call_id = ?", (cid,))]
            conn.close()
        except Exception as e:  # noqa: BLE001 - recorded, the other cases go on
            result.error = str(e)
    return result


def failures(r: Result) -> list[str]:
    return [f"error: {r.error}"] if r.error else r.case.check(r)


def transcript(r: Result) -> str:
    out = []
    for text, resp in r.turns:
        out.append(f"Retailer: {text}")
        for t in resp.get("tools", []):
            out.append(f"   [{t['name']}] " + ("ok" if t["ok"] else f"REFUSED: {t['error']}"))
        out.append(f"Agent ({resp.get('seconds', 0):.1f}s): {resp.get('reply', '')}")
    return "\n".join(out)


def main():
    names = [a.lower() for a in sys.argv[1:]] or list(CASES_BY_NAME)
    unknown = [n for n in names if n not in CASES_BY_NAME]
    if unknown:
        print(f"Unknown case(s) {unknown}. Choose from: {', '.join(CASES_BY_NAME)}")
        return
    print(f"Live check on {config.LLM_PROVIDER} / {config.LLM_MODEL}: {len(names)} cases, {WORKERS} at a time\n")
    with tempfile.TemporaryDirectory() as tmp:
        template = Path(tmp) / "template.db"
        build_database(db_path=template)
        started = time.monotonic()
        with ThreadPoolExecutor(WORKERS) as pool:
            futures = {n: pool.submit(run_case, CASES_BY_NAME[n], template) for n in names}
            results = []
            for n in names:
                r = futures[n].result()
                results.append(r)
                fails = failures(r)
                secs = [resp.get("seconds", 0) for _, resp in r.turns]
                avg = f"{sum(secs) / len(secs):.1f}s/turn" if secs else ""
                print(f"  {n:15} {'PASS' if not fails else 'FAIL'}  {avg:12} {'; '.join(fails)}")

    passed = sum(not failures(r) for r in results)
    all_secs = [resp.get("seconds", 0) for r in results for _, resp in r.turns]
    print(f"\n{passed} / {len(results)} passed in {time.monotonic() - started:.0f}s. "
          f"Agent reply time: average {sum(all_secs) / max(len(all_secs), 1):.1f}s, "
          f"slowest {max(all_secs, default=0):.1f}s")
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    path = OUT_DIR / f"{datetime.now():%Y%m%d-%H%M%S}.md"
    path.write_text("\n\n".join(f"## {r.case.name}: {'PASS' if not failures(r) else 'FAIL'}\n"
                                + "".join(f"- {f}\n" for f in failures(r)) + f"\n```\n{transcript(r)}\n```"
                                for r in results))
    print(f"Transcripts: {path}")


if __name__ == "__main__":
    main()
