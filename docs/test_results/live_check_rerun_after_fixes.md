## unclear: PASS

```
Retailer: Haan ji, Friends Provisions. Boliye.
Agent (1.1s): Namaste ji, main Asha bol rahi hoon Marico ki taraf se. Kya main Friends Provisions ke owner se baat kar rahi hoon?
Retailer: para... das bottle
   [verify_identity] ok
Agent (20.9s): Parachute mein kaun sa wala chahiye ji? 500 ml plain coconut oil, 200 ml, 1 litre, ya Advansed Jasmine ya Aloe Vera?
Retailer: Parachute 500 ml, 10 piece
   [check_stock] ok
   [set_item] ok
Agent (45.6s): Parachute 500 ml 10 piece likh liya ji. Aur Nihar Naturals Coconut Oil 500 ml 3 piece le lein, jaise aap last time lete hain?
Retailer: Bas itna hi
   [read_back_order] ok
Agent (17.0s): Order read back kar deti hoon ji: Parachute Coconut Oil 500 ml, 10 piece, kul value 1,760 rupaye. Order confirm kar doon?
Retailer: Haan, theek hai, bhej do
   [confirm_order] ok
   [end_call] ok
Agent (24.2s): Shukriya ji, order place ho gaya hai. Dhanyawad!
```

## box: PASS

```
Retailer: Haan ji, Friends Provisions. Boliye.
   [verify_identity] ok
Agent (8.2s): Namaskar ji, main Asha bol rahi hoon Marico ki taraf se. Friends Provisions ke liye stock check karna tha, kya abhi baat karne ka theek samay hai ji?
Retailer: 2 box Parachute 500 ml bhej do
   [check_stock] ok
Agent (16.5s): Boxes mein kitne piece chahiye ji, ek box mein kitne piece hain?
Retailer: 24 piece total
   [set_item] ok
Agent (45.0s): 24 piece Parachute Coconut Oil 500 ml likh liya ji. Aur kuch chahiye ji, jaise last time aapne Nihar Naturals Coconut Oil 500 ml liya tha?
Retailer: Bas itna hi
   [read_back_order] ok
Agent (11.2s): Order sun lijiye ji: Parachute Coconut Oil 500 ml 24 piece, total 4224 rupaye. Bhej dein ji?
Retailer: Haan, theek hai, bhej do
   [confirm_order] ok
   [end_call] ok
Agent (5.1s): Dhanyawad ji, order confirm ho gaya hai. Agli delivery time par mil jayegi. Namaste ji!
```

## english: PASS

```
Retailer: Haan ji, Friends Provisions. Boliye.
   [verify_identity] ok
Agent (2.6s): Namaste ji, main Marico se Asha bol rahi hoon. Friends Provisions se baat ho rahi hai na? Aur abhi baat karne ka sahi samay hai ji?
Retailer: Can we talk in English please? Send 10 Parachute 500 ml.
   [check_stock] ok
   [set_item] ok
   [offer_cross_sell] ok
Agent (10.4s): 10 pieces of Parachute Coconut Oil 500 ml noted. Last time you took 3 pieces of Nihar Naturals Coconut Oil 500 ml, should I add those too?
Retailer: That's all.
   [read_back_order] ok
   [confirm_order] REFUSED: The retailer has not heard the read-back yet. Read every line and the total to them now and wait for their yes; call confirm_order on your next turn. If they have hung up, do not confirm: schedule a callback instead.
Agent (3.6s): 10 pieces of Parachute Coconut Oil 500 ml, total 1,760 rupees. Shall I confirm this order?
Retailer: Yes, please confirm it.
   [confirm_order] ok
   [end_call] ok
Agent (4.8s): Thank you so much, order placed! Have a great day.
```

## order: PASS

```
Retailer: Haan ji, Friends Provisions. Boliye.
   [verify_identity] ok
Agent (2.2s): Namaste ji, main Marico se Asha bol rahi hoon. Stock lene ke liye call kiya tha, abhi baat karne ka theek samay hai ji?
Retailer: Haan boliye
Agent (1.3s): Theek hai ji. Pichli baar aapne Parachute Coconut Oil 500 ml 6 piece liya tha, is baar 5 piece bhej dein kya?
Retailer: Parachute 500 ml, 10 piece bhej do
   [check_stock] ok
   [set_item] ok
Agent (5.2s): 10 piece Parachute Coconut Oil 500 ml likh liya ji. Aur Nihar Naturals Coconut Oil 500 ml 3 piece chahiye kya ji?
Retailer: Nahi, bas itna hi
   [read_back_order] ok
Agent (2.6s): Parachute Coconut Oil 500 ml 10 piece, total 1,760 rupaye ho gaye ji. Isko confirm kar dein?
Retailer: Haan, theek hai, bhej do
   [confirm_order] ok
   [end_call] ok
Agent (81.3s): Shukriya ji, order place ho gaya hai. Namaste!
```