"""Step 5a - The call server: runs live calls over HTTP.

The voice front end (the browser call page in step 5b) turns the retailer's speech
into text, sends it here, and speaks the agent's reply. This server just holds the
live calls and passes each thing the retailer says to the SalesAgent - all the
business rules stay in the agent's tools, exactly as in the text chat.

Run it:   .venv/bin/uvicorn app.server:app --port 8000
Try it:   open http://127.0.0.1:8000/docs  (an interactive page listing every endpoint)

Endpoints
  GET  /retailers                  the retailers you can call (do-not-call ones are marked)
  POST /calls                      start a call            {"retailer_id": "R003"}
  POST /calls/{call_id}/say        one retailer turn       {"text": "...", "confidence": 0.92}
  POST /calls/{call_id}/hang-up    the retailer hangs up   {"last_words": ""}
  GET  /calls/{call_id}            the call's live state: order, transcript, outcome
"""
import json
import threading
import time
from dataclasses import dataclass, field
from pathlib import Path

from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse
from pydantic import BaseModel

from app import config, engine, llm
from app.agent import SalesAgent, Turn
from app.config import DB_PATH
from app.db import connect

# Speech recognition gives a confidence from 0 to 1 for what it heard. Below this, we treat
# the words as unclear: the agent must ask the retailer to repeat, and the tools refuse to
# change or confirm the order (the same guard the CS18 scenario tests).
UNCLEAR_BELOW = 0.5


class StartCall(BaseModel):
    retailer_id: str


class Say(BaseModel):
    text: str
    # From speech recognition, 0-1. Leave out (or 0, which some browsers send when they
    # don't know) to skip the check - e.g. when typing instead of speaking.
    confidence: float | None = None


class HangUp(BaseModel):
    last_words: str = ""


def is_unclear(text: str, confidence: float | None) -> bool | None:
    """True/False from the confidence; None means unknown (the agent then looks for [unclear] markers)."""
    if not text.strip():
        return True
    if confidence is None or confidence <= 0:
        return None
    return confidence < UNCLEAR_BELOW


@dataclass
class LiveCall:
    agent: SalesAgent
    conn: object
    lock: threading.Lock = field(default_factory=threading.Lock)  # one turn at a time per call


def create_app(new_conv=llm.new_conversation, db_path: Path = DB_PATH) -> FastAPI:
    """new_conv and db_path can be swapped in tests (a fake model, a temporary database)."""
    app = FastAPI(title="Marico telecalling agent - call server")
    calls: dict[str, LiveCall] = {}

    def get_call(call_id: str) -> LiveCall:
        if call_id not in calls:
            raise HTTPException(404, f"No call {call_id}")
        return calls[call_id]

    def state(call: LiveCall) -> dict:
        s = call.agent.session
        return {
            "call_id": s.call_id, "retailer_id": s.retailer_id,
            "retailer_name": s.profile["retailer_name"], "language": s.profile["preferred_language"],
            "ended": s.ended, "outcome": s.outcome, "order_id": s.order_id,
            "order": s._order_summary(), "read_back_done": s.read_back_of == s.lines and bool(s.lines),
            "transcript": s.transcript,
        }

    def turn_result(call: LiveCall, turn: Turn, seconds: float) -> dict:
        return {
            "reply": turn.reply,
            "tools": [{"name": e.name, "ok": e.result["ok"], "error": e.result.get("error")}
                      for e in turn.tool_events],
            "seconds": round(seconds, 2),
            **state(call),
        }

    def run_turn(call: LiveCall, action) -> dict:
        """Run one agent turn, turning model/network problems into a clear HTTP error."""
        with call.lock:
            start = time.monotonic()
            try:
                turn = action()
            except Exception as e:  # noqa: BLE001
                msg = llm.friendly_error(e)
                if msg is None:
                    raise
                raise HTTPException(503, msg) from e
            return turn_result(call, turn, time.monotonic() - start)

    @app.get("/")
    def call_page():
        """The browser call page: speak as the retailer, hear the agent, watch the order."""
        return FileResponse(Path(__file__).parent / "static" / "index.html")

    @app.get("/dashboard")
    def dashboard():
        """What the calls have produced so far: orders, callbacks, complaints, escalations, insights."""
        conn = connect(db_path)
        try:
            def rows(sql, args=()):
                return [dict(r) for r in conn.execute(sql, args)]
            products = {p["sku_id"]: p for p in rows("SELECT sku_id, brand, category, mrp_inr FROM products")}
            # Who a record is about: name, city, language, distributor.
            WHO = "r.retailer_name, r.city, r.state, r.preferred_language AS language, r.distributor_id"

            orders = rows(f"SELECT o.order_id, o.call_id, o.retailer_id, {WHO}, o.order_value_inr, o.status, "
                          "o.confirmation_quote, o.created_at, o.order_json FROM orders o "
                          "JOIN retailers r USING (retailer_id) ORDER BY o.created_at DESC LIMIT 50")
            for o in orders:
                o["record"] = json.loads(o.pop("order_json"))
                o["lines"] = [{**line, "brand": products.get(line["sku_id"], {}).get("brand"),
                               "category": products.get(line["sku_id"], {}).get("category"),
                               "mrp_inr": products.get(line["sku_id"], {}).get("mrp_inr")}
                              for line in o["record"]["lines"]]
                o["pieces"] = sum(line["quantity"] for line in o["lines"])

            calls = rows(f"SELECT c.call_id, c.retailer_id, {WHO}, c.outcome, c.summary, c.order_id, "
                         "c.started_at, c.ended_at, c.transcript_json FROM call_log c "
                         "JOIN retailers r USING (retailer_id) ORDER BY c.ended_at DESC LIMIT 50")
            for c in calls:
                c["transcript"] = json.loads(c.pop("transcript_json") or "[]")
            transcripts = {c["call_id"]: c["transcript"] for c in calls}
            for o in orders:
                o["transcript"] = transcripts.get(o["call_id"], [])

            # Totals over every call and order, not just the latest 50 shown.
            outcomes = {r["outcome"]: r["n"] for r in rows("SELECT outcome, COUNT(*) n FROM call_log GROUP BY 1")}
            total_calls = sum(outcomes.values())
            n_orders, value = conn.execute("SELECT COUNT(*), COALESCE(SUM(order_value_inr), 0) FROM orders").fetchone()
            top = {}
            for (order_json,) in conn.execute("SELECT order_json FROM orders"):
                for line in json.loads(order_json)["lines"]:
                    t = top.setdefault(line["sku_id"], {"product": line["product"], "pieces": 0, "value_inr": 0,
                                                        "orders": 0})
                    t["pieces"] += line["quantity"]
                    t["value_inr"] += line["line_value_inr"]
                    t["orders"] += 1
            follow = lambda table: rows(f"SELECT t.*, {WHO} FROM {table} t JOIN retailers r USING (retailer_id) "  # noqa: E731
                                        "ORDER BY t.created_at DESC LIMIT 50")
            callbacks, complaints, escalations = follow("callbacks"), follow("complaints"), follow("escalations")
            return {
                "kpis": {"calls": total_calls, "orders": n_orders, "order_value_inr": value,
                         "avg_order_value_inr": round(value / n_orders) if n_orders else 0,
                         "pieces": sum(t["pieces"] for t in top.values()),
                         "conversion_pct": round(100 * outcomes.get("ORDER_PLACED", 0) / total_calls, 1)
                         if total_calls else 0.0,
                         "follow_ups": len(callbacks) + len(complaints) + len(escalations)},
                "outcomes": outcomes, "orders": orders, "calls": calls,
                "top_products": sorted(top.values(), key=lambda t: -t["value_inr"])[:8],
                "callbacks": callbacks, "complaints": complaints, "escalations": escalations,
                "insights": follow("insights"), "do_not_call": follow("dnc_requests"),
            }
        finally:
            conn.close()

    @app.get("/retailers")
    def retailers():
        conn = connect(db_path)
        try:
            ids = [r[0] for r in conn.execute("SELECT retailer_id FROM retailers ORDER BY retailer_id")]
            out = []
            for rid in ids:
                p = engine.retailer_profile(conn, rid)
                out.append({"retailer_id": rid, "name": p["retailer_name"], "city": p["city"],
                            "language": p["preferred_language"], "do_not_call": bool(p["do_not_call_flag"])})
            return out
        finally:
            conn.close()

    @app.post("/calls", status_code=201)
    def start_call(body: StartCall):
        conn = connect(db_path, any_thread=True)
        try:
            agent = SalesAgent(conn, body.retailer_id.upper(), new_conv=new_conv)
        except PermissionError as e:       # on the do-not-call list
            conn.close()
            raise HTTPException(403, str(e)) from e
        except KeyError as e:              # unknown retailer
            conn.close()
            raise HTTPException(404, str(e)) from e
        except llm.LLMSetupError as e:
            conn.close()
            raise HTTPException(503, str(e)) from e
        call = LiveCall(agent, conn)
        calls[agent.session.call_id] = call
        return {**state(call), "model": f"{config.LLM_PROVIDER} / {config.LLM_MODEL}"}

    @app.post("/calls/{call_id}/say")
    def say(call_id: str, body: Say):
        call = get_call(call_id)
        if call.agent.session.ended:
            raise HTTPException(409, "This call has already ended.")
        unclear = is_unclear(body.text, body.confidence)
        text = body.text.strip() or "[inaudible]"
        return run_turn(call, lambda: call.agent.respond(text, unclear=unclear))

    @app.post("/calls/{call_id}/hang-up")
    def hang_up(call_id: str, body: HangUp | None = None):
        call = get_call(call_id)
        last_words = body.last_words if body else ""
        return run_turn(call, lambda: call.agent.hang_up(last_words))

    @app.get("/calls/{call_id}")
    def get_state(call_id: str):
        return state(get_call(call_id))

    return app


app = create_app()
