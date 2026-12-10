# D. Business Impact Assessment

| Lever | How the agent moves it | Indicator to track |
|---|---|---|
| **Retailer engagement** | Every outlet gets a call when it's due, in its preferred window and language, with history-aware suggestions ("last time you took 6"). The long tail that human teams skip is covered. | Outlets contacted per cycle; reach rate; complaint closure time |
| **Calling productivity** | One worker handles thousands of calls a day. There are no idle calls: `call_plan` only dials shops whose expected order is at least 50% of their typical order. Human representatives take only escalations. | Calls per day; orders per hour; share escalated to a human |
| **Order conversion** | The agent calls at the right moment (stock estimated to be running out), suggests a ready quantity, offers a substitute when an item is out of stock instead of losing the sale, and books a callback when the retailer is busy. | Orders per connected call; recovered out-of-stock demand |
| **Average order value (AOV)** | Quantity sized to cover the shop until its next order cycle; one cross-sell per call (trial packs and trade-ups such as 200 ml → 500 ml). | AOV; lines per order; cross-sell take rate |
| **Assortment penetration** | Cross-sell targets each shop's gap category (e.g. Livon or Saffola Oats) with low-risk trial quantities. | New SKUs per outlet; repeat rate of trial SKUs |
| **Cost per order** | Variable cost of about ₹3 per call against a loaded human cost per call (below) | ₹ per call; ₹ per order |
| **Data quality and market intelligence** | Structured orders with no transcription errors, plus captured competitor schemes and unmet demand | Insights logged per week |

## Indicative cost model (assumptions, to validate in a pilot)

| | Human telecaller | AI agent |
|---|---|---|
| Cost | ₹25,000/month loaded salary + ₹5,000 overheads = ₹30,000 | Telephony + STT + TTS + LLM, ≈ ₹3 per call (see Architecture) |
| Calls | about 120 connected calls a day, 25 days a month = 3,000 a month | Unlimited parallel calls, within each shop's preferred window |
| **Cost per call** | **≈ ₹10** | **≈ ₹3** |
| Conversion (orders per call) | 35% (assumption) | 30% at launch, 35% or more after tuning (assumption) |
| **Cost per order** | **≈ ₹29** | **≈ ₹9–10** |

**At scale** (5 lakh calls a day):
- AI: about ₹15 lakh a day.
- Human equivalent: about 4,200 telecallers ≈ ₹50 lakh a day.
- That is **roughly 3× cheaper**, before counting the extra orders from long-tail coverage and higher AOV.

**Upside example:**
- 3 lakh additional outlets reached per day × 30% conversion × ₹1,500 average order = **₹13.5 crore in additional orders a day**.
- This is illustrative only; the real figure depends on the pilot.

**What stays human:** complaints, negotiations and relationship visits. The agent frees representatives' time for the high-value conversations.
