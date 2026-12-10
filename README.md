# Marico AI-Powered General Trade Telecalling Agent — Prototype

An AI voice sales agent ("Asha") that calls kirana retailers on behalf of Marico. It speaks the
retailer's language, recommends products from their purchase history, checks distributor stock,
handles units and corrections, reads the order back, and only books it on an explicit "yes".
Every call produces structured records: orders, callbacks, complaints, escalations, insights and
do-not-call requests.

**Design principle:** *the language model handles the conversation; deterministic code enforces
every business rule.* The model can only change an order through tools, and the tools refuse anything
that breaks a rule: more than the stock, "boxes" with no known size, confirming before the read-back,
or acting on unclear speech. So a model mistake cannot turn into a wrong order.

## Quick start (about 5 minutes)

Requires **Python 3.10 or newer** (tested on 3.14) and Google Chrome for the voice page.

```bash
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
cp .env.example .env              # then paste a Sarvam key (https://dashboard.sarvam.ai) or a free Gemini key
.venv/bin/python -m app.load_data # builds data/marico.db from data/Marico_Synthetic_Data.xlsx
.venv/bin/uvicorn app.server:app --port 8000
```

Open **http://127.0.0.1:8000** in **Google Chrome**:

1. Pick a retailer (e.g. *R003 Friends Provisions, Delhi*) and press **Call retailer**.
2. Answer by voice (mic button, hands-free) or by typing: *"Haan ji, Friends Provisions. Boliye."*
3. Try: *"Parachute 500 ml, 10 piece bhej do"*, *"Saffola Oats 20 piece"* (only 13 in stock),
   *"2 box bhej do"* (asks for pieces), *"5% discount do"*, *"kisi insaan se baat karao"*...
4. Watch the **live order panel**, and the **business rules** applied each turn (refused tools are shown in red).
5. Open the **Dashboard** tab: orders (the structured records a distributor system would ingest),
   outcomes, conversion, callbacks, complaints, escalations, competitor insights and do-not-call.

There is also a terminal chat: `.venv/bin/python -m app.chat R003`.

## What it does (capabilities from the brief)

| Capability | How |
|---|---|
| Identify retailer, verify identity before sharing anything | `verify_identity` must succeed before the call brief is available; a wrong person hears no shop details |
| Speak the retailer's language | Opens in the preferred language from the master data, follows switches (Hindi, Hinglish, English, regional) |
| Recommend from purchase history | `engine.recommend`: due items ranked by preferred brand, then line value |
| How much to recommend | `daily = avg_monthly / 30`, `left = max(0, last − daily × days_since)`, `suggest = ceil(daily × cycle − left)`, capped at stock |
| Never sell more than the distributor has | `set_item` / `confirm_order` refuse above stock; stock re-checked at confirmation |
| Out of stock → alternatives | `engine.alternatives` within substitute groups, closest price first |
| Units ("box", "peti") | Refused unless the size in pieces is known; the agent must ask |
| Ambiguous product ("Parachute small bottle") | `check_stock` lists the sizes and variants; `set_item` refuses until the exact product is confirmed |
| Read-back and explicit yes | `confirm_order` refuses unless the current order was read back in an *earlier* turn, and the retailer's own last words contain a clear yes ("bas itna hi" is not a yes) |
| Unclear speech | Low speech-recognition confidence or `[unclear]` → tools refuse to change or confirm; the agent asks to repeat |
| One cross-sell per call | `offer_cross_sell` works once; never after a complaint |
| No discounts | There is no discount tool; price requests go to a human |
| Complaints, callbacks, human requests, do-not-call, competitor insights | Dedicated tools write structured rows; do-not-call is enforced before dialling |
| Honest outcome | `end_call` refuses an outcome that doesn't match the records (e.g. ORDER_PLACED with no confirmed order) |
| Honest AI disclosure | The agent never claims to be human |

## Testing

| Suite | What | Result |
|---|---|---|
| `pytest` | 99 offline tests: data layer, engine maths, every tool rule, agent loop, call server, scenario checks (no API key needed) | all pass |
| `python -m app.scenarios` | All 19 Marico call scenarios: a simulated retailer (LLM) talks to the agent, then **hard checks on the database** plus an **LLM judge** | Sarvam: 14/19 on the full run; the 5 misses were test-harness glitches (simulator empty replies, judge output format). After fixing the harness, all 5 passed ([report](docs/test_results/scenarios_sarvam_full_run.md)). Gemini: 18/19, then CS09 fixed ([report](docs/test_results/scenarios_full_run.md)) |
| `python -m app.live_check hard` | 19 harder situations: price and delivery questions, "dedh darjan", other brands, prompt injection, an angry retailer, asking about other shops, staff answering, silence, Tamil and Marathi calls | 19/19 on Sarvam |
| `python -m app.live_check` | 16 scripted calls through the HTTP call server, checked in code | 16/16 on Gemini ([report](docs/test_results/live_check_16_cases.md)); 16/16 on Sarvam in 73 s ([report](docs/test_results/live_check_sarvam.md)) |

## Project structure

```
app/
  load_data.py   Excel workbook -> SQLite (reference tables rebuilt; operational tables kept)
  store.py       operational tables: orders, order_lines, callbacks, complaints, escalations, insights, dnc_requests, call_log
  engine.py      business engine: call plan, recommendations, quantities, alternatives, cross-sell
  call_tools.py  CallSession: the tools the agent uses; every business rule is enforced here
  agent.py       SalesAgent: system prompt + tool loop; unclear-speech and hang-up handling
  llm.py         provider layer: Sarvam (sarvam-105b, default), Gemini, Groq, Ollama
  server.py      FastAPI call server + dashboard API
  static/        browser voice call page + dashboard (Web Speech API speech-to-text and text-to-speech)
  scenarios.py   19-scenario harness (simulated retailer + hard checks + LLM judge)
  live_check.py  fast scripted self-test through the call server
  chat.py        terminal chat
docs/            deliverables B–E, presentation, test reports
tests/           offline test suite
```

## Deliverables

- **A. Working prototype:** this repository (voice call page, call server, agent, dashboard)
- **B. Product and technology architecture + scaling to 5 lakh outlets a day:** [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md)
- **C. Business logic:** [docs/BUSINESS_LOGIC.md](docs/BUSINESS_LOGIC.md)
- **D. Business impact assessment:** [docs/IMPACT.md](docs/IMPACT.md)
- **E. Future roadmap:** [docs/ROADMAP.md](docs/ROADMAP.md)
- **Solution Presentation (5 slides: architecture, tech stack, key integrations):** [docs/Solution_Presentation.pptx](docs/Solution_Presentation.pptx)
- **Scalability Approach (3 slides: pilot → 5 lakh retailers across geographies and languages):** [docs/Scalability_Approach.pptx](docs/Scalability_Approach.pptx)
- **Extended deck (12 slides):** [docs/Marico_AI_Telecalling_Agent.pptx](docs/Marico_AI_Telecalling_Agent.pptx)

## Configuration

`.env` (see `.env.example`): `LLM_PROVIDER` (sarvam | gemini | groq | ollama), `SARVAM_API_KEY` / `GEMINI_API_KEY`, `LLM_MODEL`
(default `sarvam-105b`; Gemini default `gemini-3.5-flash-lite`), and `SIM_MODEL` / `JUDGE_MODEL` for the test harness.

## Known limitations (prototype)

- **Latency:** on Sarvam (sarvam-105b) a reply typically takes 1–3 s, with occasional slower turns; the free Gemini tier
  was slower (1–5 s with rate-limit stalls). Production
  would use streaming speech-to-text, LLM and text-to-speech on a paid tier (see the roadmap).
- **Voice:** uses the browser's built-in speech recognition and synthesis (Chrome). Production would use
  telephony plus Indic speech models (e.g. Sarvam) and phone-line audio.
- **Data:** synthetic workbook in SQLite; production would integrate with the distributor's DMS/ERP for live stock and order push.
