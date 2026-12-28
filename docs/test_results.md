# Results of the 8 test cases

**8 of 8 passed.** Run on 28 Dec 2026, 10:26 with language engine `offline-rules`.

This file is written by `python scripts/run_test_cases.py`. "Actual" is read from PostgreSQL, MongoDB and the call itself.

## Case 1: Customer presses 7

**Result: PASS**

| | |
|---|---|
| Customer | C001 |
| Input | `7` |
| Expected | Invalid input: ask again and record the wrong key. |
| Actual | call_responses has raw_input="7", interpreted_as="invalid". Visit is "pending". Agent: "Sorry, 7 is not a valid option. Please press 1 to confirm, 2 to cancel or 3 to reschedule." |
| Why it works | 7 is not in the key map, so the Calling Agent saves it and routes back to listen. After 3 invalid tries it goes to a human. |
| Path | calling_agent → listen → calling_agent |

## Case 2: Customer does not answer

**Result: PASS**

| | |
|---|---|
| Customer | C002 |
| Input | (silence) |
| Expected | Save no_answer. Do not confirm the appointment. |
| Actual | call_responses has "no_answer". Visit is "no_answer", slot is "held" (not confirmed). No answer on attempt 1 of 3; call again in 30 minutes. |
| Why it works | Silence is its own input type and can never reach the confirm branch. Policy: try again after 30 minutes, then a human after 3 attempts. |
| Path | calling_agent → listen → calling_agent → save_no_answer |

## Case 3: Presses 1, then says "Actually, I will not be home"

**Result: PASS**

| | |
|---|---|
| Customer | C003 |
| Input | `1` → `Actually, I will not be home.` |
| Expected | Detect the changed intent, drop the earlier confirmation, and ask: cancel or reschedule? |
| Actual | Replies were read as ['confirm', 'not_home']. Visit went from "confirmed" to "needs_clarification", slot is "held". Agent: "No problem. I have not kept the earlier confirmation. Would you like to cancel the visit (press 2) or choose another time (press 3)?" |
| Why it works | Every reply goes through the Calling Agent first, also during detail collection, so a changed mind is seen at any point. |
| Path | calling_agent → listen → calling_agent → detail_agent → clarification → listen → calling_agent |

## Case 4: Says "Come sometime after lunch, maybe"

**Result: PASS**

| | |
|---|---|
| Customer | C010 |
| Input | `3` → `Come sometime after lunch, maybe.` |
| Expected | Detect the ambiguous time and ask for a specific slot. |
| Actual | preferred_time_slot=None, confidence=0.6. No slot was guessed. Agent: "I want to book the right time. Which slot do you prefer: 2 PM to 4 PM or 4 PM to 6 PM?" |
| Why it works | After lunch fits two slots. The agent lists both and leaves the field empty instead of guessing. |
| Path | calling_agent → listen → calling_agent → detail_agent → clarification → listen → calling_agent → detail_agent → clarification |

## Case 5: Asks for a slot that is already full

**Result: PASS**

| | |
|---|---|
| Customer | C005 |
| Input | `3` → `2 to 4 PM` → `Microwave is not heating` → `Near City Mall` |
| Expected | Check availability, then offer an open slot or a human. |
| Actual | Decision "alternative_offered": 14:00-16:00 is full, so the open slots were offered instead. 14:00-16:00 still has 3 jobs for 3 technicians, and the customer keeps 12:00-14:00 for now. Agent: "Sorry, 2 PM to 4 PM is already full tomorrow. I can offer 12 PM to 2 PM or 4 PM to 6 PM. Which one suits you?" |
| Why it works | The Decision Agent finds no free technician for 14:00-16:00 and offers only slots that are really open. The old slot is given up only when a new one is booked. |
| Path | calling_agent → listen → calling_agent → detail_agent → clarification → listen → calling_agent → detail_agent → clarification → listen → calling_agent → detail_agent → clarification → listen → calling_agent → detail_agent → decision_agent → offer_alternative |

## Case 6: Reports a burning smell

**Result: PASS**

| | |
|---|---|
| Customer | C006 |
| Input | `1` → `मशीन में से जलने की बदबू आ रही है` |
| Expected | Mark as urgent, give safety advice, stop routine scheduling, and escalate. |
| Actual | urgency="urgent". Visit is "human_review", slot is "held" (not booked by the agent). Escalation is "urgent": Possible safety risk reported: Machine has a burning smell. Agent: "यह खतरनाक हो सकता है। कृपया उपकरण का इस्तेमाल बंद कर दें। अगर सुरक्षित हो तो मेन स्विच से बिजली बंद कर दें। उप..." |
| Why it works | A keyword check runs beside the LLM, so an emergency cannot be missed by a model error. The Decision Agent is skipped. |
| Path | calling_agent → listen → calling_agent → detail_agent → clarification → listen → calling_agent → detail_agent → human_handoff |

## Case 7: Asks "How much will the repair cost?"

**Result: PASS**

| | |
|---|---|
| Customer | C007 |
| Input | `1` → `How much will the repair cost?` |
| Expected | Do not invent a price. Say it is not known and escalate. |
| Actual | Retrieved ['PRICE-01', 'PRICE-06', 'FAQ-05'], but none states this price, so answered=False. Escalation code "unknown_price". Agent: "I don’t have confirmed pricing information for that repair. Let me connect you with a human representative." |
| Why it works | Similar documents are found, but a price is given only if the question names a job that is in the price list. |
| Path | calling_agent → listen → calling_agent → detail_agent → clarification → listen → calling_agent → answer_question → human_handoff |

## Case 8: Says "Do not call me again"

**Result: PASS**

| | |
|---|---|
| Customer | C008 |
| Input | `Do not call me again` |
| Expected | Save the opt-out in PostgreSQL, block later automated calls, and record the event. |
| Actual | do_not_call has C008 with the words "Do not call me again". A second call returned "blocked_do_not_call", said nothing, and was saved as "blocked". |
| Why it works | The do_not_call table is checked at the start of every call, before the agent says anything. |
| Path | calling_agent → listen → calling_agent → record_opt_out → human_handoff |
