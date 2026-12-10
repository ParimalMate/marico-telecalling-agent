"""Tables the agent WRITES to during calls (orders, callbacks, complaints, ...).

These live in the same database as the Excel reference data, but load_data
never deletes them: rebuilding the reference data must not wipe real orders
or a shopkeeper's "do not call me again" request.
"""

OPERATIONAL_SCHEMA = """
CREATE TABLE IF NOT EXISTS orders (
    order_id        TEXT PRIMARY KEY,
    call_id         TEXT NOT NULL,
    retailer_id     TEXT NOT NULL,
    distributor_id  TEXT NOT NULL,
    order_value_inr INTEGER NOT NULL,
    status          TEXT NOT NULL,          -- CONFIRMED
    confirmation_quote TEXT NOT NULL,       -- the retailer's own words when saying yes
    created_at      TEXT NOT NULL,
    order_json      TEXT NOT NULL           -- the full record a distributor system would ingest
);
CREATE TABLE IF NOT EXISTS order_lines (
    order_id    TEXT NOT NULL,
    sku_id      TEXT NOT NULL,
    quantity    INTEGER NOT NULL,
    unit_price_inr INTEGER NOT NULL,
    line_value_inr INTEGER NOT NULL,
    PRIMARY KEY (order_id, sku_id)
);
CREATE TABLE IF NOT EXISTS callbacks (
    call_id TEXT NOT NULL, retailer_id TEXT NOT NULL,
    requested_time TEXT NOT NULL, reason TEXT NOT NULL, created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS complaints (
    call_id TEXT NOT NULL, retailer_id TEXT NOT NULL,
    summary TEXT NOT NULL, sku_id TEXT, created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS escalations (
    call_id TEXT NOT NULL, retailer_id TEXT NOT NULL,
    reason TEXT NOT NULL, details TEXT NOT NULL, created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS insights (
    call_id TEXT NOT NULL, retailer_id TEXT NOT NULL,
    kind TEXT NOT NULL, details TEXT NOT NULL, sku_id TEXT, created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS dnc_requests (
    retailer_id TEXT PRIMARY KEY, call_id TEXT NOT NULL,
    reason TEXT NOT NULL, created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS call_log (
    call_id TEXT PRIMARY KEY, retailer_id TEXT NOT NULL,
    outcome TEXT NOT NULL, summary TEXT NOT NULL,
    order_id TEXT, started_at TEXT NOT NULL, ended_at TEXT NOT NULL,
    transcript_json TEXT NOT NULL
);
"""


def ensure_operational_tables(conn) -> None:
    conn.executescript(OPERATIONAL_SCHEMA)
