# E. Future Roadmap: prototype to production

## Gaps that matter most
1. **Latency is the #1 gap.** A reply takes 1–5 s per turn on the free-tier LLM, with occasional stalls from free-tier rate limits. The target is under 1 s to the first audio. The fixes:
   - streaming STT → LLM → TTS, so speech starts at the first sentence;
   - fewer tool rounds per turn (pre-load the brief; batch tool calls);
   - a short filler line ("ek second ji…") while tools run;
   - paid, low-latency model endpoints, with prompt caching.
2. **Telephony.** Connect real calls through an Indian CPaaS (Exotel, Plivo or Knowlarity) over SIP or WebSocket media streams, with voice activity detection and barge-in, so the retailer can interrupt the agent.
3. **Indic speech quality.** Use Sarvam or Google STT and TTS tuned for Hindi, Marathi, Tamil, Telugu, Bengali, Kannada and code-mixed speech, with custom vocabulary for brand and SKU names (Parachute, Saffola, Livon, Nihar).

## Phased plan
| Phase | Duration | Scope |
|---|---|---|
| **0. Hardening** | 2–3 weeks | Streaming voice pipeline; production telephony; Postgres; secrets and config; error budgets; the 19 scenarios and surprise cases as a CI regression gate; more languages |
| **1. Pilot** | 4 weeks | One distributor and about 2,000 outlets, Hindi plus one regional language. A/B test against human telecallers on a matched outlet set. Every escalation goes to a human console. Daily review of call samples. |
| **2. Integration** | 4–6 weeks | Live DMS/ERP inventory with reservation at confirmation; order push to the DMS; payment and credit-limit checks; scheme engine so promotions are approved centrally, never invented by the agent |
| **3. Scale** | ongoing | Multi-region dialler; about 4,000 concurrent channels; model routing per language; cost dashboards; learned demand and quantity model |

## Production requirements checklist
- **Compliance:**
  - TRAI NCPR / DND scrubbing, plus the brand's own DNC list (already enforced in code).
  - Call-recording consent and an AI disclosure at the start of the call.
  - Calling-hour limits.
  - Data Protection (DPDP Act 2023) compliance for retailer personal data.
- **Human handoff console:** live transfer or callback queue for representatives, carrying the call summary, transcript and order state.
- **Analytics dashboard:**
  - Calls, outcomes, conversion, AOV, cross-sell take rate, out-of-stock substitutions, complaints, competitor insights.
  - Broken down by distributor, region, language and SKU.
- **Experimentation:** A/B testing of pitch wording, suggestion count, cross-sell rules and call timing.
- **Multilingual QA:**
  - Native-speaker review of sampled calls.
  - The LLM-judge harness extended to every language.
  - Surprise-scenario red-teaming.
- **Monitoring:** latency per stage, ASR confidence, tool-refusal rates, model errors, cost per call; alerts and automatic fallback to a backup model or provider.
- **Security and PII:**
  - Least-privilege access and encrypted storage.
  - Phone numbers masked in logs.
  - A retention policy for recordings.

## Pilot success KPIs
- Order conversion within 5 percentage points of human telecallers.
- AOV equal to or higher than human telecallers.
- Wrong orders (stock, unit or SKU errors) at **0**.
- Escalation rate under 15%.
- Under 1.5 s median reply latency.
- Under ₹4 per call.
- Retailer satisfaction (CSAT) of at least 4/5 on post-call SMS.
