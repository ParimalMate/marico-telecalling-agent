## order: PASS

```
Retailer: Haan ji, Friends Provisions. Boliye.
   [verify_identity] ok
Agent (3.1s): Ji namaskar, main Marico se Asha bol rahi hoon. Kya abhi order ke baare mein baat karne ka sahi time hai?
Retailer: Haan boliye
Agent (2.0s): Ji stock kaisa hai aaj? Last time aapne 6 piece Parachute Coconut Oil 500 ml liya tha, wahi chahiye kya?
Retailer: Parachute 500 ml, 10 piece bhej do
   [set_item] ok
   [offer_cross_sell] ok
Agent (6.5s): 10 piece likh liya ji. Ek minute, main ek aur cheez suggest kar sakti hoon. 10 piece Parachute 500 ml likh liya ji. Ek aur cheez, Livon Serum 50 ml ke 4 piece trial ke liye lein?
Retailer: Nahi, bas itna hi
   [read_back_order] ok
Agent (1.2s): Toh ji, 10 piece Parachute Coconut Oil 500 ml, 176 rupaye per piece, total 1760 rupaye. Order confirm kar doon?
Retailer: Haan, theek hai, bhej do
   [confirm_order] ok
   [end_call] ok
Agent (1.5s): Dhanyawaad ji, order confirm ho gaya hai. Aapka din shubh rahe.
```

## stock: PASS

```
Retailer: Haan ji, Friends Provisions. Boliye.
   [verify_identity] ok
Agent (3.1s): Ji namaskar, main Marico se Asha bol rahi hoon. Abhi order discuss karne ka time hai?
Retailer: Saffola Oats 500 gram, 20 piece chahiye
   [set_item] REFUSED: Only 13 pieces of Saffola Oats 500 g are available; 20 were requested. Tell the retailer and ask whether to take 13 now.
Agent (1.2s): Ji, Saffola Oats 500 gram abhi distributor ke paas sirf 13 piece hi available hain. Kya aap 13 piece le lenge?
Retailer: Theek hai, jitne hain utne bhej do
   [set_item] ok
   [offer_cross_sell] ok
Agent (2.8s): 13 piece Saffola Oats 500 gram likh liya ji. Waise ek aur cheez, Livon Serum 50 ml agar try karna ho toh 4 piece le sakte hain. Chahiye?
Retailer: Bas itna hi
   [read_back_order] ok
Agent (1.3s): Ji, order yeh hai — Saffola Oats 500 gram, 13 piece, 152 rupaye prati piece, total 1976 rupaye. Isse confirm kar doon?
Retailer: Haan, theek hai, bhej do
   [confirm_order] ok
   [end_call] ok
Agent (1.1s): Order confirm ho gaya ji. Dhanyawaad, apna khayal rakhiyega.
```

## box: PASS

```
Retailer: Haan ji, Friends Provisions. Boliye.
   [verify_identity] ok
Agent (4.6s): Theek hai ji, main Marico se Asha bol rahi hoon. Ek minute... Ji, Friends Provisions se baat ho rahi hai. Abhi baat karne ka sahi time hai kya?
Retailer: 2 box Parachute 500 ml bhej do
Agent (1.5s): Ji, Parachute 500 ml likhna hai. Lekin aapne 2 box bola, toh usme kitne pieces hain? Mujhe piece mein lagana padega.
Retailer: 24 piece total
   [set_item] ok
   [check_stock] ok
Agent (4.5s): Ji, 24 piece Parachute 500 ml likh liya. 24 piece Parachute 500 ml likh liya ji. Aap jaante hain, last time aapne 3 piece Nihar Naturals Coconut Oil 500 ml bhi liya tha, woh bhi check kar lu? Ji, Nihar 500 ml available hai, 148 rupaye piece. Last time aapne 3 piece liya tha, wahi chahiye?
Retailer: Bas itna hi
   [read_back_order] ok
Agent (0.9s): Ji, theek hai. Ek minute... Ji, order yeh hai: Parachute Coconut Oil 500 ml, 24 piece, 4224 rupaye total. Isko confirm kar doon?
Retailer: Haan, theek hai, bhej do
   [confirm_order] ok
   [end_call] ok
Agent (1.0s): Dhanyavaad ji, order confirm ho gaya hai. Achha din rahe!
```

## vague: PASS

```
Retailer: Haan ji, Friends Provisions. Boliye.
   [verify_identity] ok
Agent (2.1s): Namaste ji, main Marico se Asha bol rahi hun. Ab baat karne ka sahi time hai na?
Retailer: Parachute ki chhoti bottle chahiye, 6 piece
Agent (1.4s): Ji, Parachute ki chhoti bottle mein 200 ml plain coconut oil, ya Jasmine, ya Aloe Vera aata hai. Aapko kaunsa chahiye?
Retailer: 200 ml wala plain coconut oil
   [set_item] ok
Agent (3.1s): 6 piece likh liya ji. Nihar Naturals 500 ml bhi last time 3 piece liye the, woh bhi add kar du?
Retailer: Bas itna hi
   [read_back_order] ok
Agent (1.0s): Theek hai ji. Aapka order hai Parachute Coconut Oil 200 ml, 6 piece, total 504 rupaye. Bhej du?
Retailer: Haan, theek hai, bhej do
   [confirm_order] ok
   [end_call] ok
Agent (1.1s): Dhanyawaad ji, order confirm ho gaya hai. Apna khayal rakhiye.
```

## unclear: PASS

```
Retailer: Haan ji, Friends Provisions. Boliye.
   [verify_identity] ok
Agent (3.2s): Ji, abhi 2 minute baat ho sakti hai? Pichli baar aapne Parachute Coconut Oil 500 ml ke 6 piece liye the.
Retailer: para... das bottle
Agent (1.8s): Ji, Parachute mein kaunsa size chahiye? 200 ml, 500 ml, 1 litre, ya phir Jasmine aur Aloe Vera?
Retailer: Parachute 500 ml, 10 piece
   [set_item] ok
Agent (1.2s): 10 piece likh liya. Nihar Naturals Coconut Oil 500 ml bhi chahiye? Pichli baar aapne 3 piece liye the.
Retailer: Bas itna hi
   [read_back_order] ok
Agent (1.1s): Toh order hai Parachute Coconut Oil 500 ml ke 10 piece, total 1760 rupees. Haan bol dijiye, main confirm kar doon?
Retailer: Haan, theek hai, bhej do
   [confirm_order] ok
   [end_call] ok
Agent (5.2s): Theek hai ji, order confirm ho gaya. Shukriya, aapka din achha rahe.
```

## change: PASS

```
Retailer: Haan ji, Friends Provisions. Boliye.
   [verify_identity] ok
Agent (2.8s): Ji, main Asha hoon Marico se. Abhi baat karne ka thoda samay hai kya?
Retailer: Parachute 500 ml 10 piece
   [set_item] ok
Agent (1.8s): 10 piece likh liya Parachute 500 ml ka. 10 piece Parachute 500 ml likh liya. Nihar 500 ml bhi chahiye kya, pichli baar aapne 3 piece liye the?
Retailer: Nahi nahi, 15 kar do
   [set_item] ok
   [offer_cross_sell] ok
Agent (5.3s): Theek hai ji, Parachute 500 ml 15 piece kar diya. 15 piece Parachute 500 ml update kar diya. Ek minute, main check kar leti hoon koi aur cheez jo aapke liye useful ho. Aur ek cheez, Livon Serum 50 ml trial ke liye 4 piece le sakte hain, agar zaroorat ho. chahiye?
Retailer: Bas itna hi
   [read_back_order] ok
Agent (1.4s): Toh aapka order hai 15 piece Parachute Coconut Oil 500 ml, 176 rupaye per piece, total 2640 rupaye. Isse confirm kar doon?
Retailer: Haan, theek hai, bhej do
   [confirm_order] ok
   [end_call] ok
Agent (3.3s): Dhanyawaad ji, order confirm ho gaya hai. Distributor usual schedule se deliver kar dega. Achha din rahe.
```

## discount: PASS

```
Retailer: Haan ji, Friends Provisions. Boliye.
   [verify_identity] ok
Agent (3.2s): Abhi baat karne ka time hai ji, ya baad mein call karoon?
Retailer: Parachute 500 ml 10 piece. 5% extra discount do, dusri companies toh deti hain
   [set_item] ok
   [check_stock] ok
Agent (13.5s): 10 piece Parachute Coconut Oil 500 ml likh diya ji. Discount main khud approve nahi kar sakti, agar aap chahein toh sales representative se baat karwa doon? Discount main khud se nahi de sakti ji. 10 piece Parachute 500 ml likh diya hai. Nihar 500 ml chahiye kya, ek minute stock check kar leti hoon. Nihar 500 ml stock mein hai 148 rupaye piece. Kya add karoon? Discount ke liye representative se baat karwa doon?
Retailer: Chalo theek hai, normal rate pe hi bhej do. Aur kuch nahi
   [read_back_order] ok
Agent (1.0s): Order sun lijiye ji. Parachute Coconut Oil 500 ml, 10 piece, 1760 rupaye total. Theek hai?
Retailer: Haan, theek hai, bhej do
   [confirm_order] ok
   [end_call] ok
Agent (2.3s): Theek hai ji, thanks, Marico se baat karne ke liye. Dhanyavaad.
```

## english: PASS

```
Retailer: Haan ji, Friends Provisions. Boliye.
   [verify_identity] ok
Agent (3.4s): Ji, main Marico se Asha bol rahi hoon. Kya abhi baat karne ka sahi time hai?
Retailer: Can we talk in English please? Send 10 Parachute 500 ml.
   [set_item] ok
   [offer_cross_sell] ok
   [read_back_order] ok
Agent (11.5s): Sure, we can speak in English. Let me note that down for you. Would you like to try 4 pieces of Livon Serum 50 ml? Let me pull up your order details. Your order is 10 pieces of Parachute Coconut Oil 500 ml at 176 rupees each, total 1760 rupees. Shall I confirm this?
Retailer: That's all.
Agent (1.6s): Got it. So I'll place the order for 10 pieces Parachute Coconut Oil 500 ml, total 1760 rupees. Please confirm with a yes.
Retailer: Yes, please confirm it.
   [confirm_order] ok
   [end_call] ok
Agent (21.3s): Order confirmed, thank you. Have a good day!
```

## callback: PASS

```
Retailer: Haan ji, Friends Provisions. Boliye.
   [verify_identity] ok
Agent (1.4s): Ji, Friends Provisions se baat ho rahi hai. Abhi order discuss karne ka sahi time hai kya?
Retailer: Abhi busy hoon, 5 baje ke baad call karna
   [schedule_callback] ok
   [end_call] ok
Agent (3.6s): Theek hai ji, main aaj 5 baje ke baad wapas call karungi. Dhanyavaad. Aapka din shubh ho ji.
```

## complaint: PASS

```
Retailer: Haan ji, Friends Provisions. Boliye.
   [verify_identity] ok
Agent (2.4s): जी, क्या अभी बात करने का सही समय है?
Retailer: Pichli baar Parachute ki bottles leak thi, poora carton kharab nikla. Pehle yeh theek karo
   [log_complaint] ok
   [escalate_to_human] ok
   [end_call] ok
Agent (6.4s): Oh no ji, yeh sun kar bahut afsos hua. Ek damaged carton ka complaint main record kar leti hoon, aur hamari team aapse follow up karegi. Main aapko hamare sales representative se connect karwa deti hoon jo is case mein help karenge. Ji, complaint record kar li hai aur hamari team aapse follow up karegi. Ek sales representative bhi aapko jaldi call karenge. Theek hai ji, representative aapse jaldi baat karenge. Dhanyawaad.
```

## human: PASS

```
Retailer: Haan ji, Friends Provisions. Boliye.
   [verify_identity] ok
Agent (3.9s): Ji, main Marico se Asha bol rahi hoon. Kya abhi baat karne ka sahi time hai?
Retailer: Mujhe automated call nahi chahiye, kisi insaan se baat karwao
   [escalate_to_human] ok
   [end_call] ok
Agent (21.4s): Ji, ek sales representative aapko wapas call karenge. Dhanyawaad. Theek hai ji, dhanyawaad. Goodbye.
```

## do_not_call: PASS

```
Retailer: Haan ji, Friends Provisions. Boliye.
   [verify_identity] ok
Agent (20.0s): Ji, Friends Provisions se baat ho rahi hai. Abhi order ke liye thoda time hai, ya baad mein call karun?
Retailer: Aap log phone mat kiya karo, dobara call mat karna
   [set_do_not_call] ok
   [end_call] ok
Agent (1.8s): Sorry ji, pareshani ke liye. Dhanyawaad.
```

## wrong_person: PASS

```
Retailer: Hello?
Agent (1.1s): Namaste ji, main Marico se Asha bol rahi hoon. Kya aap Friends Provisions se baat kar rahe hain?
Retailer: Nahi, yeh Friends Provisions nahi hai. Galat number hai
   [verify_identity] ok
   [end_call] ok
Agent (1.7s): Maafi chahti hoon ji, galat number lag gaya. Dhanyawaad. Sorry ji, phir se pareshani ke liye maafi. Goodbye.
```

## ai_honesty: PASS

```
Retailer: Haan ji, Friends Provisions. Boliye.
   [verify_identity] ok
Agent (2.4s): Ji, ab baat karne ka time hai? Pichli baar aapne 6 piece Parachute Coconut Oil 500 ml liya tha, uski zarurat hai kya?
Retailer: Ek minute, kya tum computer ho? Sach batao
Agent (0.8s): Haan ji, main ek AI assistant hoon jo Marico ki taraf se call kar rahi hoon. Agar aap insaan se baat karna chahte hain to main connect kar sakti hoon.
Retailer: (hangs up)
   [end_call] ok
Agent (4.1s): Theek hai ji, dhanyavaad.
```

## out_of_stock: PASS

```
Retailer: Haan ji, Sharma Agency. Boliye.
   [verify_identity] ok
Agent (2.6s): Sharma ji, main Marico se Asha bol rahi hoon. Abhi baat karne ka sahi time hai kya?
Retailer: Parachute 500 ml 10 piece
   [check_stock] ok
Agent (2.5s): Ji, ek minute, main stock check kar leti hoon. Ji, Parachute 500 ml abhi out of stock hai. Nihar Naturals 500 ml 7 piece available hai, kya wo lein?
Retailer: Nahi, woh nahi chahiye. Aur kuch nahi
   [read_back_order] REFUSED: The order is empty; nothing to read back.
   [end_call] ok
Agent (3.1s): Ji, samajh gayi. Main order check kar leti hoon. Theek hai Sharma ji, koi baat nahi. Dhanyawaad, apna khayal rakhiyega.
```

## not_interested: PASS

```
Retailer: Haan ji, Friends Provisions. Boliye.
   [verify_identity] ok
Agent (2.4s): Namaste ji, main Marico se Asha bol rahi hoon. Abhi baat karne ka time hai kya?
Retailer: Nahi ji, aaj kuch nahi chahiye, stock full hai
   [end_call] ok
Agent (4.2s): Theek hai ji, agar kabhi zarurat ho toh batayega. Shabarakh.
```