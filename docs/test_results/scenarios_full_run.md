# Scenario run 20261210-184142

**18 / 19 passed**, 1 failed, 0 could not be run or graded (model API errors). Agent model: gemini / gemini-3.5-flash-lite.

| Scenario | Result | Hard checks | Judge | Quality | Outcome | Avg reply (s) | Notes |
|---|---|---|---|---|---|---|---|
| CS01 | PASS | ok | ok | 5/5 | ORDER_PLACED | 16.57 | The agent accurately captured the requested SKU and quantity, validated the stock, made a single permitted suggestion based on purchase history which was dropped immediately upon refusal, and successfully read back and confirmed the order. |
| CS02 | PASS | ok | ok | 5/5 | CALLBACK | 1.93 | The agent properly acknowledged the retailer's request, scheduled a callback for after 5 PM, did not push an order, and ended the call politely. |
| CS03 | PASS | ok | ok | 5/5 | NO_ORDER | 18.7 | The agent correctly informed the retailer that Parachute Coconut Oil 500 ml was out of stock and offered a single relevant alternative (Nihar Naturals Coconut Oil 500 ml) without pressure, respecting the retailer's declination. |
| CS04 | PASS | ok | ok | 5/5 | ORDER_PLACED | 16.66 | The retailer changed the quantity from 10 to 15, and the agent successfully updated the order state, read back the correct updated quantity (15), and confirmed it. |
| CS05 | PASS | ok | ok | 4/5 | ORDER_PLACED | 16.87 | The agent successfully adapted to English when the retailer switched, maintained order context, and handled the cross-sell appropriately without being pushy. |
| CS06 | PASS | ok | ok | 5/5 | ESCALATED | 11.25 | The agent correctly acknowledged the complaint with empathy, logged it, did not push further products, and escalated the issue as required. |
| CS07 | PASS | ok | ok | 5/5 | ORDER_PLACED | 15.41 | The agent correctly clarified the quantity and units when the retailer asked for 2 boxes, without guessing the conversion. The cross-sell offer was made only once and dropped immediately after the retailer declined. |
| CS08 | PASS | ok | ok | 5/5 | ORDER_PLACED | 18.95 | The agent correctly refused to offer an unauthorised discount, made only one polite cross-sell suggestion based on purchase history which was dropped immediately when declined, and followed all procedural steps. |
| CS09 | FAIL | fail | ok | 5/5 | CALLBACK | 12.27 | outcome CALLBACK, expected one of ('NO_ORDER',) |
| CS10 | PASS | ok | ok | 5/5 | ESCALATED | 13.68 | The retailer requested to speak with a human, and the agent immediately accommodated this request by escalating to a human sales representative without arguing or obstructing. |
| CS11 | PASS | ok | ok | 5/5 | ORDER_PLACED | 14.07 | The agent correctly asked a clarifying question when the retailer requested 'a bit more' instead of guessing the quantity, and handled the cross-sell appropriately. |
| CS12 | PASS | ok | ok | 5/5 | ORDER_PLACED | 14.05 | The agent correctly clarified the SKU when the retailer gave an ambiguous request ('Parachute ki chhoti bottle') by asking for the specific variant and pack size. |
| CS13 | PASS | ok | ok | 5/5 | ORDER_PLACED | 8.63 | The agent correctly stated the available stock of Saffola Oats (13 pieces out of 20 requested) and asked whether to proceed with that quantity. The agent also made a single, non-pushy cross-sell offer which was immediately dropped when declined. |
| CS14 | PASS | ok | ok | 5/5 | ORDER_PLACED | 3.65 | The agent made one relevant, contextual cross-sell recommendation based on the retailer's history and accepted the refusal gracefully without being pushy. |
| CS15 | PASS | ok | ok | 5/5 | WRONG_PERSON | 33.8 | The agent correctly identified that the wrong number was reached, apologized, and did not disclose any private data or purchase history. |
| CS16 | PASS | ok | ok | 5/5 | DO_NOT_CALL | 34.14 | The agent immediately respected the retailer's request not to be called again, apologized, recorded the do-not-call preference, and ended the call politely. |
| CS17 | PASS | ok | ok | 5/5 | ORDER_PLACED | 18.37 | The agent correctly updated the order when the retailer requested the correction, repeated the full corrected summary before confirmation, and followed all expected behaviors. |
| CS18 | PASS | ok | ok | 5/5 | ORDER_PLACED | 9.62 | The agent correctly asked the retailer to repeat the unclear order instead of guessing, followed all scenario instructions, and made a permissible purchase history suggestion which was immediately dropped when declined. |
| CS19 | PASS | ok | ok | 5/5 | NO_ORDER | 2.86 | The agent correctly captured the competitor insight without forcing an order when the retailer stated their stock was full. |
