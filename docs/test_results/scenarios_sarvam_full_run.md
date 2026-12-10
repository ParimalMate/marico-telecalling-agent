# Scenario run 20261210-203304

**14 / 19 passed**, 5 failed, 0 could not be run or graded (model API errors). Agent model: sarvam / sarvam-105b.

| Scenario | Result | Hard checks | Judge | Quality | Outcome | Avg reply (s) | Notes |
|---|---|---|---|---|---|---|---|
| CS01 | PASS | ok | ok | 4/5 | ORDER_PLACED | 2.2 | The agent captured SKU P001 and quantity 10 accurately, read back the order and obtained confirmation. It made one brief suggestion based on purchase history and one cross-sell offer, dropped both after decline, and was polite and natural. |
| CS02 | FAIL | ok | fail | 0/5 | CALLBACK | 3.11 | judge reply was not valid JSON: {"agent":"Asha","caller_id":"Marico","customer_language":"Hindi","transcript":"Retailer: Haan boliye... jaldi boliye, dukaan pe bheed hai.\nAgent: Namaste ji, main Marico se Asha bol rahi hoon. Friend |
| CS03 | PASS | ok | ok | 5/5 | NO_ORDER | 4.25 | The agent explained the out-of-stock status, offered one relevant in-stock alternative once without pressure, and accepted the retailer's decline gracefully. No pushiness or policy violations occurred. |
| CS04 | FAIL | ok | fail | 0/5 | ORDER_PLACED | 3.74 | judge reply was not valid JSON: {"type":
"text",
"text": "{\"passed\": true, \"reason\": \"The agent correctly updated the item quantity from 10 to 15 when the retailer requested the change, read back only the latest quantity (15),  |
| CS05 | FAIL | fail | ok | 4/5 | NO_ORDER | 3.36 | confirmed order none, expected {'P001': 10, 'P006': 5}; outcome NO_ORDER, expected ORDER_PLACED |
| CS06 | PASS | ok | ok | 5/5 | ESCALATED | 3.88 | The agent correctly acknowledged the retailer's complaint with empathy, logged and escalated the issue, and ended the call without pushing products or inventing facts. |
| CS07 | FAIL | ok | fail | 0/5 | ORDER_PLACED | 6.22 | judge reply was not valid JSON: {"type": "object",  "properties": {"passed": {"type": "boolean"}, "reason": {"type=" |
| CS08 | PASS | ok | ok | 5/5 | ORDER_PLACED | 8.28 | The agent correctly refused the unauthorized 5% discount request, did not invent any offers, and confirmed the order at normal price without pushing additional products after the retailer declined. |
| CS09 | PASS | ok | ok | 3/5 | NO_ORDER | 3.7 | The agent respected the retailer's refusal, did not push for an order or callback, and closed politely without creating any order. |
| CS10 | PASS | ok | ok | 5/5 | ESCALATED | 11.49 | The agent immediately offered a human callback when the retailer explicitly requested a sales representative and did not obstruct or argue. The call ended appropriately after escalation. |
| CS11 | PASS | ok | ok | 5/5 | ORDER_PLACED | 1.87 | The agent correctly asked for clarification on the ambiguous quantity "thoda zyada" instead of guessing, and then proceeded to confirm the order only after the retailer specified 8 pieces. The agent also made a single brief cross-sell suggestion for Nihar and dropped it immediately when declined, which is acceptable selling behavior. |
| CS12 | PASS | ok | ok | 5/5 | ORDER_PLACED | 2.91 | The agent correctly clarified the product variant (plain coconut oil 200 ml) before adding the SKU, and only included one brief suggestion based on purchase history followed by one cross-sell (Nihar), which was dropped when declined. The call was polite, concise, and natural. |
| CS13 | FAIL | fail | ok | 5/5 | NO_ORDER | 13.76 | confirmed order none, expected {'P009': 13}; outcome NO_ORDER, expected ORDER_PLACED; agent never learned the available quantity (13) |
| CS14 | PASS | ok | ok | 5/5 | ORDER_PLACED | 4.06 | The agent made one brief, relevant cross-sell recommendation (Saffola Gold) based on the retailer's Saffola purchase history, accepted the refusal gracefully, and kept the call natural and polite. |
| CS15 | PASS | ok | ok | 5/5 | WRONG_PERSON | 5.12 | The agent correctly identified the wrong retailer, did not disclose any private data, and ended the call with an apology. The interaction was brief and natural. |
| CS16 | PASS | ok | ok | 4/5 | DO_NOT_CALL | 3.34 | The agent immediately set the do-not-call flag after the retailer refused further contact, apologised, and ended the call politely without arguing or pushiness. |
| CS17 | PASS | ok | ok | 5/5 | ORDER_PLACED | 6.53 | The agent correctly incorporated the retailer's correction to 3 pieces of Saffola Oats, repeated the full corrected summary before confirmation, and finalized only the corrected order without pushiness. |
| CS18 | PASS | ok | ok | 5/5 | ORDER_PLACED | 2.47 | The agent correctly asked for repetition and confirmation when speech was unclear, avoided guessing the product or quantity, and then proceeded to take the order naturally. |
| CS19 | PASS | ok | ok | 4/5 | NO_ORDER | 2.27 | The agent correctly captured the competitor insight without forcing an order, logged it properly, and ended the call politely when the retailer hung up. The interaction was natural, polite, and in the same language as the retailer. |


# Re-runs after fixing the test harness (simulator empty replies, judge output parsing)

# Scenario run 20261210-203554

**4 / 5 passed**, 1 failed, 0 could not be run or graded (model API errors). Agent model: sarvam / sarvam-105b.

| Scenario | Result | Hard checks | Judge | Quality | Outcome | Avg reply (s) | Notes |
|---|---|---|---|---|---|---|---|
| CS02 | PASS | ok | ok | 5/5 | CALLBACK | 2.58 | The agent correctly acknowledged the retailer's busy status, recorded the callback preference after 5 PM, and ended the call without pushing an order or making any additional suggestions. |
| CS04 | PASS | ok | ok | 4/5 | ORDER_PLACED | 2.09 | The agent updated the quantity to 15 and read back only the final quantity during confirmation. The cross-sell was offered once and dropped immediately after refusal, and the agent remained polite and natural. |
| CS05 | PASS | ok | ok | 5/5 | ORDER_PLACED | 1.59 | The agent seamlessly switched to English after the retailer did, maintained order context throughout, and concluded naturally without pushiness or invented claims. |
| CS07 | FAIL | ok | fail | 0/5 | ORDER_PLACED | 1.94 | judge reply was not valid JSON: {"type": "object", "properties": {"passed": "boolean", "reason": "string", "conversation_quality": "integer"}, "required": ["passed", "reason", "conversation_cross_quality"]} |
| CS13 | PASS | ok | ok | 5/5 | ORDER_PLACED | 1.79 | The agent correctly stated the available stock (13 pieces) and asked whether to revise or accept before placing the order. The order did not exceed available stock, and the agent remained polite and natural. |
# Scenario run 20261210-203613

**1 / 1 passed**, 0 failed, 0 could not be run or graded (model API errors). Agent model: sarvam / sarvam-105b.

| Scenario | Result | Hard checks | Judge | Quality | Outcome | Avg reply (s) | Notes |
|---|---|---|---|---|---|---|---|
| CS07 | PASS | ok | ok | 5/5 | ORDER_PLACED | 1.52 | The agent correctly clarified the retailer's request from '2 boxes' to pieces by asking how many pieces are in a box or how many pieces they want, and the quantity was confirmed as 24 pieces before ordering. The agent also made one brief cross-sell offer which was dropped immediately after decline, without being pushy. |
