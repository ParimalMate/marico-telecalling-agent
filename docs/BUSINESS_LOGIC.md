# C. Business Logic

Every rule below is enforced in code (`app/engine.py`, `app/call_tools.py`), not just written in the prompt.

## 1. When to call a retailer (`engine.call_plan`)
1. **Never call** a shop with the do-not-call flag in the workbook, or one that asked on a call not to be called again (recorded in `dnc_requests`). R001, R025 and R082 are never dialled; the call server refuses them with HTTP 403.
2. Estimate the **expected order value** as the sum of everything the recommendation engine would suggest today.
3. **Call only if the expected order value is at least 50% of the shop's typical order value.** Otherwise the shop bought recently, so the call is *deferred* and re-checked tomorrow. On the sample data, 81 shops are called, 16 are deferred and 3 are DNC.
4. Calls are prioritised by **highest expected order value first**, and each shop is called in its **preferred calling window**. If the retailer is busy, the agent offers a callback, books it only if accepted, and doesn't push.

## 2. What to recommend (`engine.recommend`)
- Products the shop **already buys** (from purchase history) that it is likely running low on.
- **Out-of-stock products are never offered.** If the retailer asks for one, the agent offers an in-stock **substitute** from an explicit substitute group: coconut oils, Saffola edible oils, Saffola Oats or Livon serums. Substitutes are ranked by closest price, then same brand; a deodorant is never offered for a hair serum.
- **Order:** the shop's preferred brands first, then highest line value. The top 4 are the pitch list (`PITCH_COUNT`); the rest stay in the brief in case the retailer asks.
- On the call, the agent makes **at most one** suggestion from history. Every reason it gives must come from the shop's data, such as "last time you took 6". It never invents claims like "popular" or "new stock".

## 3. How much to recommend (`engine.suggest_quantity`)
```
daily rate      = average monthly quantity / 30
estimated left  = max(0, last order qty − daily rate × days since last order)
needed          = daily rate × the shop's usual days between orders
suggest         = ceil(needed − estimated left)      (0 if they still have enough)
suggest         = min(suggest, distributor stock)
```
**Example (R003, Parachute 500 ml).** The shop last ordered 6 and has sold through it, so the suggestion is 5. If the retailer then asks for more than the distributor holds, `set_item` refuses. For example, a request for 20 Saffola Oats when 13 are in stock is refused, and the agent offers the 13 available. **The system never accepts more than is in stock**, and stock is re-checked at confirmation.

## 4. When to cross-sell (`engine.cross_sell`, `offer_cross_sell`)
- **At most one cross-sell per call**, offered only after the main order is captured. This is enforced by the tool.
- The candidate comes from the shop's `cross_sell_opportunity` in the workbook, for example "Livon / Set Wet personal care", "Saffola Oats", or "Parachute 200 ml → 500 ml trade-up". It must be in stock and not already recommended.
- **Quantity:** if the shop has never bought the product, a small trial quantity sized by shop segment (High 6, Medium 4, Low or rural 2). If it already stocks it, its last quantity.
- **Skipped** after a complaint, or when the retailer has already said "bas / aur kuch nahi" ("that's all"). One "no" is final.

## 5. When to escalate to a human (`escalate_to_human`)
| Trigger | What the agent does |
|---|---|
| Retailer asks for a person or sales representative | Escalates immediately, without arguing (`asked_for_human`) |
| Complaint about a past order (wrong quantity, leakage) | Acknowledges with empathy, logs the complaint, offers a sales representative (`complaint`); no selling afterwards |
| Discount or scheme demanded beyond the agent's authority | Says it can't give one; if the retailer insists, a representative calls back (`discount_request`). There is no discount tool. |
| Repeated misunderstanding, or the model declines to continue | Hands off to a human (`repeated_misunderstanding` / `other`) |

## 6. Guardrails (code, not prompt)
| Rule | How it is enforced |
|---|---|
| Identity first | Nothing about the shop (history, order values) is revealed until `verify_identity`. A wrong person gets an apology and no data. |
| Units | Only pieces (or dozen). **Box, peti, carton, case are refused**, so the agent must ask how many pieces. It never guesses a pack conversion. |
| Exact product | When a request fits several sizes or variants (e.g. three 200 ml Parachute products), `set_item` refuses until the exact product is confirmed. |
| Unclear speech | If speech recognition confidence is below 0.5, or the transcript contains `[unclear]`, the order can't be changed or confirmed, and the agent asks the retailer to repeat. |
| Read-back before confirm | `confirm_order` refuses unless the current order was read back **and the retailer heard it in an earlier turn**. Any change requires a fresh read-back. |
| Honest outcomes | `end_call` refuses an outcome that doesn't match the records. For example, "ORDER_PLACED" without a confirmed order, or "CALLBACK" without one booked. |
| Honesty | The agent says it is an AI assistant calling for Marico if asked, and offers a human. |
| Language | The agent opens in the shop's preferred language, then follows the retailer, including Hinglish and English. The order survives the switch. |

## Output: structured order record
```json
{"order_id": "ORD-…", "call_id": "CALL-…", "retailer_id": "R003", "distributor_id": "D…",
 "lines": [{"sku_id": "P001", "product": "Parachute Coconut Oil 500 ml", "quantity": 10, "unit": "piece",
            "unit_price_inr": 176, "line_value_inr": 1760}],
 "order_value_inr": 1760, "price_basis": "distributor_billing_price", "status": "CONFIRMED",
 "confirmation_quote": "Haan, theek hai, bhej do", "language": "Hindi", "created_at": "…"}
```
