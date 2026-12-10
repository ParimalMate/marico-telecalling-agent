# B. Product and Technology Architecture

## Design principle

**The language model talks; deterministic code decides.** The LLM handles the conversation: language, tone, understanding Hinglish, handling interruptions. Every business rule is enforced in Python tools the model must call. These include stock, units, prices, read-back before confirmation, do-not-call (DNC), discounts and outcomes. A prompt can be ignored; a tool that refuses cannot. As a result, the model can make mistakes, but it cannot create a wrong order record.

## Architecture

```mermaid
flowchart LR
    R[Retailer<br/>speaks] -->|audio| STT[Speech-to-text<br/>+ confidence]
    STT -->|text, confidence| S[Call server<br/>FastAPI app/server.py]
    S --> A[Sales agent loop<br/>app/agent.py]
    A <-->|messages + tool calls| L[LLM<br/>Sarvam sarvam-105b<br/>provider layer app/llm.py]
    A -->|tool calls| T[Call tools / rule engine<br/>app/call_tools.py]
    T --> E[Recommendation engine<br/>app/engine.py]
    T --> D[(SQLite<br/>reference + operational tables)]
    E --> D
    X[Marico Excel workbook] -->|app/load_data.py| D
    A -->|reply text| TTS[Text-to-speech]
    TTS -->|audio| R
    D --> O[Order JSON, callbacks,<br/>complaints, escalations,<br/>insights, call log]
```

## Components

| Layer | Prototype | Production choice |
|---|---|---|
| **Voice interface** | Browser voice call page at http://127.0.0.1:8000: Chrome Web Speech API for speech-to-text (STT) and speech synthesis for text-to-speech (TTS); hands-free; live order panel; a "business rules applied this turn" panel with refused tools in red | Telephony over SIP from an Indian CPaaS (Exotel / Plivo / Knowlarity), with streaming audio over WebSocket |
| **Speech-to-text** | Browser STT; its confidence score is passed to the server, and below 0.5 the words count as *unclear* | Sarvam (Saarika) or Google Chirp for 10+ Indian languages and code-mixed speech, streaming |
| **Text-to-speech** | Browser speech synthesis | Sarvam Bulbul or Google/Azure Indic neural voices, streamed sentence by sentence |
| **Language model** | Sarvam sarvam-105b (Indian-language LLM, ~1–3 s replies) with tool calling, behind `app/llm.py`; Gemini 3.5 Flash-Lite also tested | Same layer; Sarvam (default), Gemini, Groq or a local Ollama model can be swapped by one setting, so each language and task can route to the cheapest model that passes the tests |
| **Conversation logic** | `app/agent.py`: persona, call flow, rules; tool loop (up to 8 rounds per turn); never silent; hang-up wrap-up turn | The same logic, run as stateless workers |
| **Rule engine (tools)** | `app/call_tools.py` (see below) | The same, backed by the distributor management system (DMS) / ERP APIs |
| **Recommendation engine** | `app/engine.py`: call plan, quantity, recommendations, substitutes, cross-sell | Plus a learned demand model, seasonality and schemes |
| **Data** | SQLite built from the Marico workbook. Reference tables (retailers, products, purchase history, inventory, preferences, scenarios) are rebuilt from Excel; operational tables (orders, order lines, callbacks, complaints, escalations, insights, DNC requests, call log) are kept across rebuilds | Postgres plus live DMS inventory, with order push to the DMS/ERP |
| **Dashboard** | Tab on the same page: KPIs (calls, orders, order value, conversion %), structured orders, outcomes, callbacks, complaints, escalations, insights, DNC | BI dashboard per distributor, region and language |
| **Call server** | `app/server.py`: `GET /retailers`, `POST /calls`, `POST /calls/{id}/say {text, confidence}`, `POST /calls/{id}/hang-up`, `GET /calls/{id}` (live order, transcript, outcome) | The same API behind a load balancer |

### Tools the agent must use
These are deterministic and validated; each one either acts or refuses with a reason:

| Tool | What it enforces |
|---|---|
| `verify_identity` | Nothing about the shop is revealed until the shop is confirmed; then it returns the call brief |
| `get_call_brief` | Gives the agent its recommendations, from history and stock |
| `check_stock` | Returns live stock, other sizes and variants, and substitutes |
| `set_item` | Pieces only (box, peti, carton refused); stock-capped; exact variant must be confirmed; blocked while speech is unclear |
| `read_back_order` | Captures the order exactly as it must be read to the retailer |
| `confirm_order` | Only after the retailer has heard the read-back in an earlier turn; stock re-checked; produces the structured order JSON |
| `offer_cross_sell` | At most one per call |
| `schedule_callback`, `log_complaint`, `escalate_to_human`, `log_insight`, `set_do_not_call` | Record callbacks, complaints, escalations, market insights and DNC requests |
| `end_call` | The outcome must match what was recorded |

There is **no discount tool**.

## Testing
- **99 offline tests** (pytest; no network): data layer, engine, every tool rule, agent loop, the call server.
- **19-scenario harness** (`app/scenarios.py`). For every Marico scenario CS01–CS19, a simulated retailer (an LLM playing a persona) talks to the agent. Checks in code verify the database state and tool events, and an LLM judge scores the conversation.
  - Latest clean run: 18/19. The one failure, CS09, was fixed and re-run, so 19/19.
- **Live self-test** (`app/live_check.py`): 16 scripted calls through the real HTTP server, 16/16 passing.

## Roadmap to scale to 5 lakh outlets a day

**Capacity:**
- 500,000 calls × about 2.5 minutes = 1.25 million call-minutes a day.
- With an 8-hour calling window, that is 1,250,000 / 480 ≈ **2,600 concurrent calls** on average.
- Plan for about 4,000 to cover peaks inside each shop's preferred window.

**Building blocks:**
1. **Dialler and scheduler.** A queue-based dialler fed nightly by `call_plan` (who is due, expected order value, preferred window). It enforces DNC (the brand's own list plus the TRAI NCPR do-not-disturb registry), retries and callbacks.
2. **Telephony.** SIP trunks from two or more Indian CPaaS vendors (about 4,000 channels) for redundancy, with regional numbers.
3. **Stateless call workers.** Each worker holds about 20–50 concurrent calls (the work is I/O-bound) and autoscales on Kubernetes. Call state lives in Redis, so any worker can resume a call.
4. **Streaming voice pipeline.** Streaming STT, then the LLM, then streaming TTS, with voice activity detection and barge-in. The target is under 1 second to the first audio.
5. **Model routing.** Each language and task goes to the cheapest model that passes the scenario suite. The stable system prompt is cached (prompt caching) and so are catalogue lookups.
6. **Data.** Inventory is synced from the DMS every 15 minutes, with a reservation step at `confirm_order`. Orders are pushed to the DMS/ERP through a queue.
7. **Observability and QA.** Every call is logged, with outcome dashboards and alerts. The scenario suite runs as a regression gate on every prompt or model change, and a human reviews a sample of calls.

**Indicative variable cost per call** (≈2.5 min; estimates to be confirmed with vendor quotes):

| Item | Assumption | ₹ per call |
|---|---|---|
| Telephony | ₹0.4–0.6 per minute (outbound, Indian CPaaS bulk rates) | 1.0–1.5 |
| STT | about ₹0.5 per minute (Indic streaming STT) | ~0.6 |
| TTS | about 1,500 characters per call | ~0.3–0.5 |
| LLM | about 15 requests × 6k input tokens, mostly cached, on a Flash-Lite class model | ~0.3–0.6 |
| **Total** | | **≈ ₹2.5–3.5** |

At 5 lakh calls a day, that is about ₹12–18 lakh a day in variable cost. The same volume would need about 4,200 full-time human telecallers (≈ ₹50 lakh a day; see IMPACT.md).
