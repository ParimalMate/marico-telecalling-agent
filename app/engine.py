"""Step 2 - Business engine: the sales rules, as plain Python.

No AI here. These functions decide the commercial questions, so the answers
are the same every time and can be explained line by line:

  * who to call today, and who never to call      -> call_plan()
  * what to recommend to a shop, and how many     -> recommend()
  * what to offer instead of an out-of-stock item -> alternatives()
  * which single product to cross-sell            -> cross_sell()

Run from the project folder to see it on the real data:
    .venv/bin/python -m app.engine            # today's call list
    .venv/bin/python -m app.engine R003       # the pre-call brief for one shop
"""
import math
import sys
from dataclasses import dataclass

from app.db import connect

# How many recommended products the agent should actively pitch on a call.
# The rest stay in the brief in case the retailer asks about them.
PITCH_COUNT = 4

# Only call a shop if the order we expect is at least this share of its typical
# order value. Below that, the shop bought recently: re-check tomorrow instead.
MIN_CALL_VALUE_RATIO = 0.5

# Trial quantity for a product the shop has never bought, by shop size.
TRIAL_QTY_BY_SEGMENT = {"High": 6, "Medium": 4, "Low": 2, "Rural / Semi-urban": 2}

# Products a shop would accept in place of each other. "Personal care" or
# "Foods" is too broad (a deodorant is no substitute for a hair serum), so the
# groups are explicit. A product not listed has no substitute.
SUBSTITUTE_GROUPS = [
    {"P001", "P002", "P003", "P004", "P005", "P017", "P018"},  # coconut oils
    {"P006", "P007", "P008"},                                  # Saffola edible oils
    {"P009", "P010", "P011"},                                  # Saffola oats
    {"P012", "P013"},                                          # Livon serum
]

# Retailer_Preferences.cross_sell_opportunity -> candidate SKUs, best first.
CROSS_SELL_CANDIDATES = {
    "Livon / Set Wet personal care cross-sell": ["P013", "P014", "P012", "P015"],
    "Saffola Oats cross-sell": ["P009", "P011", "P010"],
    "Parachute 200 ml to 500 ml trade-up": ["P001"],
    "Saffola Gold replenishment": ["P006", "P007"],
    "No clear opportunity": [],
}


@dataclass
class Recommendation:
    sku_id: str
    product: str              # e.g. "Parachute Coconut Oil 500 ml"
    brand: str
    suggested_qty: int        # what the agent proposes, already capped at stock
    last_order_qty: int       # so the agent can say "last time you took 12"
    estimated_left: float     # our estimate of units still on the shop's shelf
    unit_price: int           # distributor billing price, never MRP
    line_value: int
    available_stock: int
    limited_by_stock: bool    # True if the shop needs more than the distributor has
    preferred_brand: bool
    pitch: bool = False       # True for the top PITCH_COUNT lines


@dataclass
class CrossSell:
    sku_id: str
    product: str
    suggested_qty: int
    unit_price: int
    reason: str


@dataclass
class CallTarget:
    retailer_id: str
    retailer_name: str
    language: str
    calling_window: str
    expected_order_value: int
    typical_order_value: int
    products_due: int


@dataclass
class CallPlan:
    call: list[CallTarget]          # most valuable first
    deferred: list[CallTarget]      # something is due, but too little to be worth a call today
    do_not_call: list[str]          # never called


# ---------- lookups ----------

def data_as_of(conn) -> str:
    """The data's "today": order_date + days_since_last_order, same for every row."""
    return conn.execute(
        "SELECT MAX(date(order_date, '+' || days_since_last_order || ' days')) FROM purchase_history"
    ).fetchone()[0]


def retailer_profile(conn, retailer_id: str) -> dict:
    row = conn.execute(
        """SELECT r.*, p.preferred_calling_window, p.preferred_brands, p.purchase_frequency_days,
                  p.typical_order_value_inr, p.cross_sell_opportunity,
                  -- do-not-call if flagged in the Excel data OR requested on a call
                  (p.do_not_call_flag = 1 OR r.retailer_id IN (SELECT retailer_id FROM dnc_requests))
                      AS do_not_call_flag
           FROM retailers r JOIN retailer_preferences p USING (retailer_id)
           WHERE r.retailer_id = ?""",
        (retailer_id,),
    ).fetchone()
    if row is None:
        raise KeyError(f"Unknown retailer {retailer_id}")
    profile = dict(row)
    profile["preferred_brands"] = [b.strip() for b in profile["preferred_brands"].split(",")]
    return profile


def stock_for(conn, retailer_id: str, sku_id: str) -> int:
    """Units available at THIS retailer's distributor (retailer -> distributor -> inventory)."""
    row = conn.execute(
        """SELECT i.available_stock_units FROM retailers r
           JOIN inventory i ON i.distributor_id = r.distributor_id
           WHERE r.retailer_id = ? AND i.sku_id = ?""",
        (retailer_id, sku_id),
    ).fetchone()
    if row is None:
        raise KeyError(f"No stock row for {retailer_id}/{sku_id}")
    return row[0]


def product(conn, sku_id: str) -> dict:
    return dict(conn.execute("SELECT * FROM products WHERE sku_id = ?", (sku_id,)).fetchone())


def product_label(p: dict) -> str:
    return f"{p['product_name']} {p['pack_size']}"


# ---------- what and how much to recommend ----------

def suggest_quantity(last_qty: int, monthly_avg: int, days_since: int, cycle_days: int) -> tuple[int, float]:
    """How many units the shop needs to last until its next normal order.

    1. Daily sales rate      = monthly average / 30
    2. Estimated left        = last order - (daily rate x days since that order), never below 0
    3. Needed until next order = daily rate x the shop's usual days between orders
    4. Suggest               = needed - left, rounded up (0 if they still have enough)

    Returns (suggested_qty, estimated_left).
    """
    daily = monthly_avg / 30
    left = max(0.0, last_qty - daily * days_since)
    shortfall = daily * cycle_days - left
    return (math.ceil(shortfall) if shortfall > 0 else 0), round(left, 1)


def recommend(conn, retailer_id: str) -> list[Recommendation]:
    """Products this shop regularly buys and is likely running low on, in pitch order.

    Out-of-stock products are left out: the agent must never offer them.
    Order: preferred brands first, then highest order value first.
    """
    profile = retailer_profile(conn, retailer_id)
    rows = conn.execute(
        """SELECT h.*, p.product_name, p.pack_size, p.brand, p.distributor_billing_price_inr AS price,
                  i.available_stock_units AS stock
           FROM purchase_history h
           JOIN products p USING (sku_id)
           JOIN retailers r USING (retailer_id)
           JOIN inventory i ON i.distributor_id = r.distributor_id AND i.sku_id = h.sku_id
           WHERE h.retailer_id = ?""",
        (retailer_id,),
    ).fetchall()

    recs = []
    for r in rows:
        need, left = suggest_quantity(r["last_order_quantity_units"], r["average_monthly_quantity_units"],
                                      r["days_since_last_order"], profile["purchase_frequency_days"])
        if need == 0 or r["stock"] == 0:
            continue
        qty = min(need, r["stock"])
        recs.append(Recommendation(
            sku_id=r["sku_id"], product=f"{r['product_name']} {r['pack_size']}", brand=r["brand"],
            suggested_qty=qty, last_order_qty=r["last_order_quantity_units"], estimated_left=left,
            unit_price=r["price"], line_value=qty * r["price"], available_stock=r["stock"],
            limited_by_stock=need > r["stock"], preferred_brand=r["brand"] in profile["preferred_brands"],
        ))

    recs.sort(key=lambda x: (not x.preferred_brand, -x.line_value))
    for rec in recs[:PITCH_COUNT]:
        rec.pitch = True
    return recs


def needed_but_out_of_stock(conn, retailer_id: str) -> list[str]:
    """SKUs the shop needs now but its distributor has none of (for the agent to know, not offer)."""
    profile = retailer_profile(conn, retailer_id)
    rows = conn.execute(
        """SELECT h.* FROM purchase_history h JOIN retailers r USING (retailer_id)
           JOIN inventory i ON i.distributor_id = r.distributor_id AND i.sku_id = h.sku_id
           WHERE h.retailer_id = ? AND i.available_stock_units = 0""",
        (retailer_id,),
    ).fetchall()
    return [r["sku_id"] for r in rows
            if suggest_quantity(r["last_order_quantity_units"], r["average_monthly_quantity_units"],
                                r["days_since_last_order"], profile["purchase_frequency_days"])[0] > 0]


def alternatives(conn, retailer_id: str, sku_id: str, limit: int = 2) -> list[dict]:
    """In-stock substitutes for an unavailable SKU, from its SUBSTITUTE_GROUPS group.

    Ranked by closest price first (a stand-in for similar pack size: a 500 ml
    oil should be replaced by another ~500 ml oil, not a 200 ml one), then
    same brand as a tie-breaker.
    """
    wanted = product(conn, sku_id)
    group = next((g for g in SUBSTITUTE_GROUPS if sku_id in g), set()) - {sku_id}
    if not group:
        return []
    marks = ",".join("?" for _ in group)
    rows = conn.execute(
        f"""SELECT p.*, i.available_stock_units AS stock FROM products p
            JOIN retailers r ON r.retailer_id = ?
            JOIN inventory i ON i.distributor_id = r.distributor_id AND i.sku_id = p.sku_id
            WHERE p.sku_id IN ({marks}) AND i.available_stock_units > 0""",
        (retailer_id, *sorted(group)),
    ).fetchall()
    ranked = sorted(rows, key=lambda p: (abs(p["distributor_billing_price_inr"] - wanted["distributor_billing_price_inr"]),
                                         p["brand"] != wanted["brand"]))
    return [dict(p) for p in ranked[:limit]]


# ---------- cross-sell ----------

def cross_sell(conn, retailer_id: str, recs: list[Recommendation] | None = None) -> CrossSell | None:
    """At most ONE extra product, offered only after the main order is done.

    Uses the shop's cross_sell_opportunity. Skips candidates that are out of
    stock or already in the main recommendations. For a product the shop has
    never bought we suggest a small trial quantity.
    """
    profile = retailer_profile(conn, retailer_id)
    if recs is None:
        recs = recommend(conn, retailer_id)
    already_recommended = {r.sku_id for r in recs}
    bought = {r[0]: r for r in conn.execute(
        """SELECT sku_id, last_order_quantity_units FROM purchase_history WHERE retailer_id = ?""",
        (retailer_id,),
    )}
    opportunity = profile["cross_sell_opportunity"]
    candidates = CROSS_SELL_CANDIDATES.get(opportunity, [])
    # For a trial, prefer products the shop has never bought.
    if opportunity != "Saffola Gold replenishment":
        candidates = sorted(candidates, key=lambda s: s in bought)
    else:
        candidates = sorted(candidates, key=lambda s: s not in bought)  # refill what they already stock

    for sku in candidates:
        stock = stock_for(conn, retailer_id, sku)
        if stock == 0 or sku in already_recommended:
            continue
        p = product(conn, sku)
        if sku in bought:
            qty, reason = bought[sku][1], "the shop already stocks this; suggest repeating their last order quantity"
        else:
            qty, reason = TRIAL_QTY_BY_SEGMENT.get(profile["retailer_segment"], 2), "the shop has never bought this product; suggest a small trial quantity"
        qty = min(qty, stock)
        return CrossSell(sku_id=sku, product=product_label(p), suggested_qty=qty,
                         unit_price=p["distributor_billing_price_inr"], reason=reason)
    return None


# ---------- who to call ----------

def call_plan(conn) -> CallPlan:
    """Decide who to call today.

    1. Never call a shop on the do-not-call list.
    2. Expected order value = the sum of everything recommend() would suggest.
    3. Call only if that is at least MIN_CALL_VALUE_RATIO of the shop's typical
       order value; otherwise defer (they bought recently).
    4. Highest expected order value first. Each shop is called in its own
       preferred calling window.
    """
    targets, deferred, skipped = [], [], []
    for (rid,) in conn.execute("SELECT retailer_id FROM retailers ORDER BY retailer_id"):
        profile = retailer_profile(conn, rid)
        if profile["do_not_call_flag"]:
            skipped.append(rid)
            continue
        recs = recommend(conn, rid)
        if not recs:
            continue
        target = CallTarget(
            retailer_id=rid, retailer_name=profile["retailer_name"], language=profile["preferred_language"],
            calling_window=profile["preferred_calling_window"],
            expected_order_value=sum(r.line_value for r in recs),
            typical_order_value=profile["typical_order_value_inr"], products_due=len(recs),
        )
        worth_calling = target.expected_order_value >= MIN_CALL_VALUE_RATIO * target.typical_order_value
        (targets if worth_calling else deferred).append(target)
    targets.sort(key=lambda t: -t.expected_order_value)
    return CallPlan(call=targets, deferred=deferred, do_not_call=skipped)


# ---------- command line ----------

def print_call_plan(conn):
    plan = call_plan(conn)
    targets = plan.call
    print(f"Call plan for {data_as_of(conn)}: {len(targets)} shops to call, "
          f"{len(plan.deferred)} deferred (bought recently), "
          f"{len(plan.do_not_call)} never called (do-not-call: {', '.join(plan.do_not_call)})\n")
    print(f"{'#':>3}  {'ID':<5} {'Shop':<26} {'Language':<10} {'Window':<12} {'Due':>3}  {'Expected ₹':>10}")
    for n, t in enumerate(targets[:15], 1):
        print(f"{n:>3}  {t.retailer_id:<5} {t.retailer_name:<26} {t.language:<10} {t.calling_window:<12} "
              f"{t.products_due:>3}  {t.expected_order_value:>10,}")
    if len(targets) > 15:
        print(f"  ... and {len(targets) - 15} more")


def print_brief(conn, retailer_id: str):
    p = retailer_profile(conn, retailer_id)
    print(f"{p['retailer_id']} {p['retailer_name']}, {p['city']} | {p['preferred_language']} | "
          f"{p['retailer_segment']} {p['outlet_type']} | distributor {p['distributor_id']}")
    print(f"Calls {p['preferred_calling_window']}, orders every ~{p['purchase_frequency_days']} days, "
          f"typical order ₹{p['typical_order_value_inr']:,}, likes {', '.join(p['preferred_brands'])}")
    if p["do_not_call_flag"]:
        print("!! DO NOT CALL - this shop is on the do-not-call list")
        return
    recs = recommend(conn, retailer_id)
    print(f"\n{'':2}{'SKU':<5} {'Product':<32} {'Left':>5} {'Last':>5} {'Suggest':>7} {'Stock':>5} {'₹/unit':>6} {'Value':>7}")
    for r in recs:
        flags = ("*" if r.pitch else " ") + ("!" if r.limited_by_stock else " ")
        print(f"{flags}{r.sku_id:<5} {r.product:<32} {r.estimated_left:>5} {r.last_order_qty:>5} "
              f"{r.suggested_qty:>7} {r.available_stock:>5} {r.unit_price:>6} {r.line_value:>7,}")
    print(f"  Expected order value: ₹{sum(r.line_value for r in recs):,}   (* = pitch, ! = capped at distributor stock)")
    for sku in needed_but_out_of_stock(conn, retailer_id):
        alts = ", ".join(f"{a['sku_id']} {a['product_name']} {a['pack_size']}" for a in alternatives(conn, retailer_id, sku))
        print(f"  Needed but OUT OF STOCK: {sku} {product_label(product(conn, sku))} -> offer instead: {alts or 'nothing'}")
    cs = cross_sell(conn, retailer_id, recs)
    print(f"  Cross-sell: {cs.sku_id} {cs.product} x{cs.suggested_qty} ({cs.reason})" if cs else "  Cross-sell: none")


def main():
    with connect() as conn:
        if len(sys.argv) > 1:
            print_brief(conn, sys.argv[1].upper())
        else:
            print_call_plan(conn)


if __name__ == "__main__":
    main()
