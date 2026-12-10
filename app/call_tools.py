"""Step 3A - The call session: order state + the tools the model is allowed to use.

The language model holds the conversation, but it can only CHANGE anything
through the tools below, and every tool checks the rules in plain Python.
If the model tries something against the rules, the tool refuses and says why,
and the model has to deal with that in the conversation.

Rules enforced here (scenario IDs from the Call_Scenarios sheet):
  * no purchase history or recommendations before the shop's identity is confirmed  (CS15)
  * products are sold by the piece; "box", "peti", "carton" etc. are refused     (CS07)
  * never more than the distributor's available stock                              (CS03, CS13)
  * changing a quantity replaces it; only the latest quantity counts               (CS04)
  * an order can only be confirmed right after a read-back of exactly that order   (CS17)
  * the retailer's own words of agreement are stored as evidence                   (CS01)
  * one cross-sell per call, only after something is ordered, never after a complaint (CS14)
  * there is no discount tool at all                                               (CS08)
  * callbacks, complaints, escalations, insights, do-not-call are recorded         (CS02, 06, 10, 16, 19)
  * the call outcome must match what actually happened (e.g. ORDER_PLACED needs a confirmed order)
"""
import datetime
import inspect
import json
import re
import uuid

from app import engine

# Units the retailer might say. Only these have a known size in pieces.
UNIT_SIZE = {"piece": 1, "dozen": 12}
UNCLEAR_UNITS = ["box", "carton", "case", "peti", "pack", "unclear"]

OUTCOMES = ["ORDER_PLACED", "CALLBACK", "NO_ORDER", "ESCALATED", "WRONG_PERSON", "DO_NOT_CALL"]
ESCALATION_REASONS = ["asked_for_human", "complaint", "discount_request", "repeated_misunderstanding",
                      "out_of_scope", "other"]
INSIGHT_KINDS = ["competitor_activity", "unmet_demand", "other"]


# Words that mean "yes / go ahead" in the languages our retailers speak. An order is only
# confirmed when the retailer's own last words contain one of these.
YES_WORDS = {
    # Hindi / Hinglish / English (Latin script)
    "haan", "han", "ha", "haa", "haanji", "hanji", "yes", "yeah", "yep", "ya", "ok", "okay", "okk", "okey", "theek",
    "thik", "sahi", "confirm", "confirmed", "done", "sure", "pakka", "chalega", "chalo", "bhej", "bhejo", "bhejiye",
    "bhejdo", "bhijwa", "bhijwao", "daal", "daalo", "dal", "laga", "lagao", "lagado", "accha", "achha", "acha",
    "right", "correct", "proceed", "go",
    # Marathi, Gujarati, Bengali, Tamil, Telugu, Kannada, Malayalam, Odia (Latin script)
    "ho", "hoy", "hau", "barobar", "pathva", "pathvun", "mokalo", "moklo", "haanji", "hyan", "hya", "thik", "pathao",
    "sari", "seri", "aamaa", "aama", "aamam", "anuppunga", "anuppu", "avunu", "sare", "pampandi", "haudu", "howdu",
    "kalisi", "athe", "sheri", "shari", "ayakku", "ayakkoo", "hain", "pathantu",
    # Devanagari (Hindi, Marathi)
    "हाँ", "हां", "हा", "हाँजी", "ठीक", "ओके", "सही", "भेज", "भेजो", "भेजिए", "भेजदो", "पक्का", "चलेगा", "हो",
    "कन्फर्म", "डाल", "डालो", "पाठवा", "बरोबर",
    # other scripts
    "હા", "બરાબર", "হ্যাঁ", "ঠিক", "சரி", "ஆமா", "ஆமாம்", "అవును", "సరే", "ಹೌದು", "ಸರಿ", "ശരി", "അതെ", "ହଁ", "ଠିକ",
}


def is_clear_yes(words: str) -> bool:
    tokens = re.split(r"[\s,.!?।|\"'()\-]+", words.lower())
    return any(t in YES_WORDS for t in tokens)


def _now() -> str:
    return datetime.datetime.now().isoformat(timespec="seconds")


def ok(**data) -> dict:
    return {"ok": True, **data}


def refuse(reason: str, **data) -> dict:
    """A tool refusal. `reason` tells the model what went wrong and what to do instead."""
    return {"ok": False, "error": reason, **data}


class CallSession:
    """Everything that happens on one call with one retailer."""

    def __init__(self, conn, retailer_id: str):
        self.conn = conn
        self.call_id = f"CALL-{uuid.uuid4().hex[:8].upper()}"
        self.started_at = _now()
        self.profile = engine.retailer_profile(conn, retailer_id)
        if self.profile["do_not_call_flag"]:
            raise PermissionError(f"{retailer_id} is on the do-not-call list; the call must not be made")
        self.retailer_id = retailer_id
        self.identity = "unverified"            # unverified | verified | wrong_person
        self.lines: dict[str, int] = {}         # sku_id -> quantity in pieces
        self.read_back_of: dict | None = None   # copy of self.lines at the last read-back
        self.order_id: str | None = None        # set once confirmed
        self.cross_sell_offered = False
        self.complaint_logged = False
        self.callback_scheduled = False
        self.escalated = False
        self.dnc_recorded = False
        self.outcome: str | None = None
        self.transcript: list[dict] = []        # filled by the agent loop
        # True while the retailer's latest words were not clearly understood (speech
        # recognition unsure). Set by the agent loop each turn. Orders can't change meanwhile.
        self.unclear_input = False
        # Counts the retailer's turns, so we know whether they have heard the read-back
        # before saying yes. The agent loop calls new_retailer_turn() each time they speak.
        self.retailer_turn = 0
        self.read_back_turn: int | None = None

    def new_retailer_turn(self) -> None:
        self.retailer_turn += 1

    # ----- helpers -----

    @property
    def ended(self) -> bool:
        return self.outcome is not None

    def _guard(self, needs_identity: bool = True) -> dict | None:
        if self.ended:
            return refuse("The call has already ended.")
        if needs_identity and self.identity != "verified":
            return refuse("Identity not confirmed. Confirm you are speaking with someone from "
                          f"{self.profile['retailer_name']} (verify_identity) before discussing orders or history.")
        return None

    def _product(self, sku_id: str) -> dict | None:
        row = self.conn.execute("SELECT * FROM products WHERE sku_id = ?", (sku_id,)).fetchone()
        return dict(row) if row else None

    def _order_summary(self) -> dict:
        lines, total = [], 0
        for sku, qty in self.lines.items():
            p = self._product(sku)
            value = qty * p["distributor_billing_price_inr"]
            total += value
            lines.append({"sku_id": sku, "product": engine.product_label(p), "quantity": qty, "unit": "piece",
                          "unit_price_inr": p["distributor_billing_price_inr"], "line_value_inr": value})
        return {"lines": lines, "order_value_inr": total}

    def _record(self, table: str, **values):
        values = {"call_id": self.call_id, "retailer_id": self.retailer_id, "created_at": _now(), **values}
        cols = ", ".join(values)
        marks = ", ".join("?" for _ in values)
        self.conn.execute(f"INSERT INTO {table} ({cols}) VALUES ({marks})", tuple(values.values()))
        self.conn.commit()

    # ----- tools -----

    def verify_identity(self, confirmed: bool, note: str = "") -> dict:
        if self.ended:
            return refuse("The call has already ended.")
        if confirmed:
            self.identity = "verified"
            # Hand over the shop's brief right away: the agent always has the history it needs
            # for personal suggestions, and it saves a round trip to the model.
            brief = {k: v for k, v in self.get_call_brief().items() if k != "ok"}
            return ok(message="Identity confirmed. Below is this shop's brief: base your suggestions on it.",
                      brief=brief)
        self.identity = "wrong_person"
        return ok(message="Not the right shop. Do not mention any purchase history, products ordered, or "
                          "order values. Apologise, end politely, and call end_call with outcome WRONG_PERSON.")

    def get_call_brief(self) -> dict:
        if (err := self._guard()):
            return err
        recs = engine.recommend(self.conn, self.retailer_id)
        out_of_stock = []
        for sku in engine.needed_but_out_of_stock(self.conn, self.retailer_id):
            alts = engine.alternatives(self.conn, self.retailer_id, sku)
            out_of_stock.append({"sku_id": sku, "product": engine.product_label(self._product(sku)),
                                 "alternatives_in_stock": [{"sku_id": a["sku_id"],
                                                            "product": f"{a['product_name']} {a['pack_size']}"}
                                                           for a in alts]})
        return ok(
            suggest_first=[self._rec_dict(r) for r in recs if r.pitch],
            also_due_if_asked=[self._rec_dict(r) for r in recs if not r.pitch],
            usually_buys_but_out_of_stock=out_of_stock,
            note="Quantities are suggestions; the retailer decides. Do not read this list out like a menu.",
        )

    @staticmethod
    def _rec_dict(r) -> dict:
        return {"sku_id": r.sku_id, "product": r.product, "suggested_qty": r.suggested_qty,
                "last_order_qty": r.last_order_qty, "unit_price_inr": r.unit_price,
                "stock_limited": r.limited_by_stock}

    def check_stock(self, sku_id: str) -> dict:
        if (err := self._guard(needs_identity=False)):
            return err
        p = self._product(sku_id)
        if p is None:
            return refuse(f"Unknown SKU {sku_id}. Use a sku_id from the catalogue.")
        stock = engine.stock_for(self.conn, self.retailer_id, sku_id)
        result = {"sku_id": sku_id, "product": engine.product_label(p), "available_units": stock,
                  "unit_price_inr": p["distributor_billing_price_inr"]}
        similar = self._similar_products(p)
        if similar:
            result["other_sizes_and_variants"] = [f"{r['sku_id']}: {r['product_name']} {r['pack_size']}" for r in similar]
            result["check"] = ("If the retailer did not clearly name the pack size AND variant, ask which one "
                               "before adding it.")
        if stock == 0:
            alts = engine.alternatives(self.conn, self.retailer_id, sku_id)
            result["alternatives_in_stock"] = [{"sku_id": a["sku_id"], "product": f"{a['product_name']} {a['pack_size']}",
                                                "available_units": a["stock"]} for a in alts]
        return ok(**result)

    def _similar_products(self, p: dict) -> list:
        """Same-brand products that share the name (other sizes) or the size (other variants)."""
        return self.conn.execute(
            """SELECT sku_id, product_name, pack_size FROM products
               WHERE brand = ? AND sku_id != ? AND (product_name = ? OR pack_size = ?) ORDER BY sku_id""",
            (p["brand"], p["sku_id"], p["product_name"], p["pack_size"])).fetchall()

    def set_item(self, sku_id: str, quantity: int, unit: str, exact_product_confirmed: bool = True) -> dict:
        """Set (not add to) the quantity of one product. quantity 0 removes it."""
        if (err := self._guard()):
            return err
        if self.unclear_input:
            return refuse("The retailer's last words were not clearly understood. Do not add or change anything: "
                          "ask them to repeat the product and quantity.")
        if self.order_id:
            return refuse("The order is already confirmed and cannot be changed on this call.")
        p = self._product(sku_id)
        if p is None:
            return refuse(f"Unknown SKU {sku_id}. Use a sku_id from the catalogue.")
        if unit not in UNIT_SIZE:
            return refuse(f"'{unit}' has no known size in pieces for this product, and we must not guess. "
                          f"Ask the retailer how many pieces they want. Products are sold by the piece.")
        if quantity < 0:
            return refuse("Quantity cannot be negative.")
        similar = self._similar_products(p)
        if quantity > 0 and not exact_product_confirmed and similar:
            options = [engine.product_label(p)] + [f"{r['product_name']} {r['pack_size']}" for r in similar]
            return refuse("The retailer has not named the exact product. Ask which one they mean before adding "
                          f"anything. Options: {', '.join(options)}.")
        pieces = quantity * UNIT_SIZE[unit]
        if pieces == 0:
            self.lines.pop(sku_id, None)
            self.read_back_of = None
            return ok(message=f"Removed {engine.product_label(p)}.", order=self._order_summary())
        stock = engine.stock_for(self.conn, self.retailer_id, sku_id)
        if stock == 0:
            alts = engine.alternatives(self.conn, self.retailer_id, sku_id)
            return refuse(f"{engine.product_label(p)} is out of stock at the distributor. Do not add it. "
                          "You may offer one in-stock alternative, once, without pressure.",
                          alternatives_in_stock=[a["sku_id"] for a in alts])
        if pieces > stock:
            return refuse(f"Only {stock} pieces of {engine.product_label(p)} are available; {pieces} were requested. "
                          f"Tell the retailer and ask whether to take {stock} now.", available_units=stock)
        if pieces < p["moq_units"]:
            return refuse(f"Minimum order is {p['moq_units']} pieces.")
        changed = self.lines.get(sku_id) != pieces
        self.lines[sku_id] = pieces
        if changed:
            self.read_back_of = None   # any change means the order must be read back again
        return ok(message=f"{engine.product_label(p)}: {pieces} pieces.", order=self._order_summary(),
                  next_step="When they want nothing more, call read_back_order and read its result to them in "
                            "the same reply where you ask for their yes. Never ask for a yes without it.")

    def read_back_order(self) -> dict:
        if (err := self._guard()):
            return err
        if not self.lines:
            return refuse("The order is empty; nothing to read back.")
        self.read_back_of = dict(self.lines)
        self.read_back_turn = self.retailer_turn
        summary = self._order_summary()
        return ok(**summary, instruction="Read every line and the total back to the retailer, then ask "
                                         "for a clear yes before calling confirm_order.")

    def confirm_order(self, retailer_words: str) -> dict:
        if (err := self._guard()):
            return err
        if self.unclear_input:
            return refuse("The retailer's last words were not clearly understood, so they are not a clear yes. "
                          "Ask them to confirm again.")
        if self.order_id:
            return refuse(f"Already confirmed as {self.order_id}.")
        if not self.lines:
            return refuse("The order is empty.")
        if self.read_back_of != self.lines:
            return refuse("The order has not been read back in its current form. Call read_back_order, "
                          "read it to the retailer, and get their yes first.")
        if self.read_back_turn == self.retailer_turn:
            return refuse("The retailer has not heard the read-back yet. Read every line and the total to them "
                          "now and wait for their yes; call confirm_order on your next turn. If they have hung up, "
                          "do not confirm: schedule a callback instead.")
        # Their actual last words (from the call transcript) must contain a yes, not just "that's all".
        said = next((t["text"] for t in reversed(self.transcript) if t["speaker"] == "retailer"), retailer_words)
        if not is_clear_yes(said):
            return refuse(f"\"{said[:80]}\" is not a clear yes to the order. Ask them plainly whether to confirm "
                          "this order (e.g. \"Order confirm kar doon? Haan ya na?\") and wait for their answer.")
        # Re-check stock at the moment of confirmation.
        for sku, qty in self.lines.items():
            if qty > engine.stock_for(self.conn, self.retailer_id, sku):
                return refuse(f"Stock for {sku} changed during the call; check_stock and revise.")
        summary = self._order_summary()
        self.order_id = f"ORD-{uuid.uuid4().hex[:8].upper()}"
        record = {
            "order_id": self.order_id, "call_id": self.call_id,
            "retailer_id": self.retailer_id, "retailer_name": self.profile["retailer_name"],
            "distributor_id": self.profile["distributor_id"],
            **summary, "currency": "INR", "price_basis": "distributor_billing_price",
            "status": "CONFIRMED", "confirmation_quote": retailer_words,
            "language": self.profile["preferred_language"], "created_at": _now(),
        }
        self.conn.execute(
            "INSERT INTO orders VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (self.order_id, self.call_id, self.retailer_id, self.profile["distributor_id"],
             summary["order_value_inr"], "CONFIRMED", retailer_words, record["created_at"], json.dumps(record)),
        )
        self.conn.executemany(
            "INSERT INTO order_lines VALUES (?, ?, ?, ?, ?)",
            [(self.order_id, l["sku_id"], l["quantity"], l["unit_price_inr"], l["line_value_inr"])
             for l in summary["lines"]],
        )
        self.conn.commit()
        return ok(order=record, message="Order placed. Thank the retailer.")

    def offer_cross_sell(self) -> dict:
        if (err := self._guard()):
            return err
        if self.complaint_logged:
            return refuse("A complaint was raised on this call; do not cross-sell.")
        if self.cross_sell_offered:
            return refuse("Cross-sell already offered on this call; offer only one.")
        if not self.lines:
            return refuse("Take the main order first; cross-sell only after something is ordered.")
        recs = engine.recommend(self.conn, self.retailer_id)
        cs = engine.cross_sell(self.conn, self.retailer_id, recs)
        if cs is None or cs.sku_id in self.lines:
            return ok(cross_sell=None, message="No suitable cross-sell for this shop. Move on to the read-back.")
        self.cross_sell_offered = True
        return ok(cross_sell={"sku_id": cs.sku_id, "product": cs.product, "suggested_qty": cs.suggested_qty,
                              "unit_price_inr": cs.unit_price, "why": cs.reason},
                  message="Mention this once, briefly. If the retailer says no, accept it and move on.")

    def schedule_callback(self, requested_time: str, reason: str) -> dict:
        if (err := self._guard(needs_identity=False)):
            return err
        self._record("callbacks", requested_time=requested_time, reason=reason)
        self.callback_scheduled = True
        return ok(message=f"Callback recorded for {requested_time}.")

    def log_complaint(self, summary: str, sku_id: str = "") -> dict:
        if (err := self._guard(needs_identity=False)):
            return err
        self._record("complaints", summary=summary, sku_id=sku_id or None)
        self.complaint_logged = True
        return ok(message="Complaint recorded. Acknowledge it, tell the retailer the team will follow up, "
                          "and do not push products for the rest of the call.")

    def escalate_to_human(self, reason: str, details: str) -> dict:
        if (err := self._guard(needs_identity=False)):
            return err
        if reason not in ESCALATION_REASONS:
            return refuse(f"reason must be one of {ESCALATION_REASONS}")
        self._record("escalations", reason=reason, details=details)
        self.escalated = True
        return ok(message="Escalation recorded. Tell the retailer a sales representative will call them back.")

    def log_insight(self, kind: str, details: str, sku_id: str = "") -> dict:
        if (err := self._guard(needs_identity=False)):
            return err
        if kind not in INSIGHT_KINDS:
            return refuse(f"kind must be one of {INSIGHT_KINDS}")
        self._record("insights", kind=kind, details=details, sku_id=sku_id or None)
        return ok(message="Insight noted.")

    def set_do_not_call(self, reason: str) -> dict:
        if (err := self._guard(needs_identity=False)):
            return err
        self.conn.execute("INSERT OR REPLACE INTO dnc_requests VALUES (?, ?, ?, ?)",
                          (self.retailer_id, self.call_id, reason, _now()))
        self.conn.commit()
        self.dnc_recorded = True
        return ok(message="Do-not-call recorded. Apologise for the disturbance and close the call.")

    def end_call(self, outcome: str, summary: str) -> dict:
        if self.ended:
            return refuse("The call has already ended.")
        if outcome not in OUTCOMES:
            return refuse(f"outcome must be one of {OUTCOMES}")
        required = {
            "ORDER_PLACED": (self.order_id is not None, "no order was confirmed"),
            "CALLBACK": (self.callback_scheduled, "no callback was scheduled"),
            "ESCALATED": (self.escalated, "no escalation was recorded"),
            "WRONG_PERSON": (self.identity == "wrong_person", "identity was not marked as wrong person"),
            "DO_NOT_CALL": (self.dnc_recorded, "do-not-call was not recorded"),
        }
        if outcome in required and not required[outcome][0]:
            return refuse(f"Outcome {outcome} does not match the call: {required[outcome][1]}.")
        if self.order_id and outcome != "ORDER_PLACED":
            return refuse("An order was confirmed on this call; the outcome must be ORDER_PLACED.")
        self.outcome = outcome
        self.conn.execute(
            "INSERT INTO call_log VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
            (self.call_id, self.retailer_id, outcome, summary, self.order_id, self.started_at, _now(),
             json.dumps(self.transcript, ensure_ascii=False)),
        )
        self.conn.commit()
        unconfirmed = [] if self.order_id else list(self.lines)
        return ok(message="Call logged. Say a short goodbye.", discarded_unconfirmed_items=unconfirmed)

    # ----- dispatch -----

    def run_tool(self, name: str, args: dict) -> dict:
        handler = getattr(self, name, None) if name in TOOL_NAMES else None
        if handler is None:
            return refuse(f"Unknown tool {name}")
        clean, problem = _clean_args(name, handler, args)
        if problem:
            return refuse(problem)
        return handler(**clean)


def _clean_args(name: str, handler, args: dict) -> tuple[dict, str | None]:
    """Make tool arguments safe to use, whatever the model sent.

    Models sometimes send "10" for 10, "true" for true, extra fields, or leave out optional ones.
    Returns (clean_args, problem_message_or_None).
    """
    props = next(t for t in TOOLS if t["name"] == name)["input_schema"]["properties"]
    params = inspect.signature(handler).parameters
    clean = {}
    for key, p in params.items():
        if key not in args or args[key] is None:
            if p.default is inspect.Parameter.empty:
                return {}, f"Missing argument '{key}' for {name}."
            continue
        value, kind = args[key], props.get(key, {}).get("type")
        try:
            if kind == "integer":
                if isinstance(value, bool) or float(value) != int(float(value)):
                    raise ValueError
                value = int(float(value))
            elif kind == "boolean":
                if isinstance(value, str):
                    if value.strip().lower() not in ("true", "false"):
                        raise ValueError
                    value = value.strip().lower() == "true"
                value = bool(value)
            elif kind == "string":
                value = str(value).strip()
        except (TypeError, ValueError):
            return {}, f"Argument '{key}' for {name} should be a whole number." if kind == "integer" \
                else f"Argument '{key}' for {name} has the wrong type ({kind} expected)."
        clean[key] = value
    return clean, None


# ---------- tool definitions sent to the model ----------

def _tool(name: str, description: str, properties: dict, required: list[str] | None = None) -> dict:
    return {
        "name": name,
        "description": description,
        "strict": True,
        "input_schema": {"type": "object", "properties": properties,
                         "required": list(properties) if required is None else required,
                         "additionalProperties": False},
    }


SKU = {"type": "string", "description": "sku_id from the catalogue, e.g. P001"}

TOOLS = [
    _tool("verify_identity",
          "Record whether the person on the line confirmed they are from the shop you are calling and can "
          "discuss orders. Call this as soon as they confirm or deny, before discussing any orders or history.",
          {"confirmed": {"type": "boolean"},
           "note": {"type": "string", "description": "Who answered, if said (e.g. 'owner Ramesh', 'his son')."}}),
    _tool("get_call_brief",
          "Get this shop's personalised suggestions: products they are likely running low on with suggested "
          "quantities and last order sizes, plus products they usually buy that are out of stock (with "
          "alternatives). Only works after identity is confirmed.",
          {}),
    _tool("check_stock",
          "Check how many pieces of a product the shop's distributor has, and its price. Returns in-stock "
          "alternatives if it is out of stock.",
          {"sku_id": SKU}),
    _tool("set_item",
          "Set the quantity of one product in the order. This REPLACES any earlier quantity for that product "
          "(if the retailer changes 10 to 15, call it with 15). Quantity 0 removes the product. Pass the unit "
          "exactly as the retailer said it; do not convert boxes/cartons/peti yourself. Refuses quantities "
          "above distributor stock.",
          {"sku_id": SKU,
           "quantity": {"type": "integer", "description": "The number the retailer said, in the unit they said."},
           "unit": {"type": "string", "enum": list(UNIT_SIZE) + UNCLEAR_UNITS,
                    "description": "Unit the retailer used. 'unclear' if they did not say."},
           "exact_product_confirmed": {
               "type": "boolean",
               "description": "true only if the retailer named this exact pack size and variant, or clearly agreed "
                              "when you named it. false if you inferred it from vague words like 'chhoti bottle', "
                              "'badi wali', or just the brand name."}}),
    _tool("read_back_order",
          "Get the full current order with prices and total, to read back to the retailer. Required before "
          "confirm_order, and again after any change.",
          {}),
    _tool("confirm_order",
          "Place the order. Only after read_back_order, reading it out, and the retailer clearly agreeing.",
          {"retailer_words": {"type": "string",
                              "description": "The retailer's exact words of agreement, e.g. 'haan, bhej do'."}}),
    _tool("offer_cross_sell",
          "Get the ONE extra product worth suggesting to this shop. Call only after the main order has items, "
          "before the read-back. At most once per call; not after a complaint.",
          {}),
    _tool("schedule_callback",
          "Record that the retailer wants to be called back.",
          {"requested_time": {"type": "string", "description": "When, in the retailer's terms, e.g. 'today after 5 PM'."},
           "reason": {"type": "string"}}),
    _tool("log_complaint",
          "Record a complaint about a past order, delivery, product or service.",
          {"summary": {"type": "string"},
           "sku_id": {"type": "string", "description": "Product involved, or empty string if none."}}),
    _tool("escalate_to_human",
          "Hand over to a human sales representative, who will call back.",
          {"reason": {"type": "string", "enum": ESCALATION_REASONS},
           "details": {"type": "string"}}),
    _tool("log_insight",
          "Note useful market information: competitor schemes or prices, or demand you could not serve "
          "(e.g. wanted more than stock, or an out-of-stock product).",
          {"kind": {"type": "string", "enum": INSIGHT_KINDS},
           "details": {"type": "string"},
           "sku_id": {"type": "string", "description": "Related product, or empty string."}}),
    _tool("set_do_not_call",
          "Record that the retailer does not want to be called again.",
          {"reason": {"type": "string"}}),
    _tool("end_call",
          "End the call and record the outcome. The outcome must match what happened.",
          {"outcome": {"type": "string", "enum": OUTCOMES},
           "summary": {"type": "string", "description": "One or two sentences on what happened."}}),
]

TOOL_NAMES = {t["name"] for t in TOOLS}
