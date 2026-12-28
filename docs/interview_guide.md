# Preparing for the 20-minute review

You must be able to explain every part. Read the files in the order below, run them, and change something small in each one.

## Read the code in this order (about 2 hours)

1. `graph/state.py`: what travels through the graph
2. `graph/workflow.py`: the nodes, then the edges at the end
3. `agents/calling_agent.py`: follow `handle_reply` and `_route` for "press 1"
4. `agents/detail_agent.py`: `collect` and `ask_next`
5. `services/scheduling.py`: `book` is the most important function in the project
6. `models/tables.py`: find the unique constraint
7. `services/llm.py`: `_run` shows the whole LLM chain
8. `rag/knowledge_base.py`: `_answer`

## A 20-minute plan

| Minutes | Topic |
|---|---|
| 0-2 | The problem, and the three agents in one sentence each |
| 2-7 | Live demo: a normal call, "I will not be home", the burning smell |
| 7-11 | The graph: state, conditional edges, `interrupt()`, handoff |
| 11-14 | Databases: why two, and how double booking is prevented |
| 14-16 | RAG: why the price question is refused |
| 16-18 | Integration design |
| 18-20 | Limitations and next steps |

## Likely questions

**Why LangGraph and not simple if/else code?**
A call has loops, pauses and several endings. LangGraph gives typed state, explicit routes, saved state between replies, and a trace of every step. Without it, I would have to build the pausing and saving myself.

**How does the graph wait for the customer?**
The `listen` node calls `interrupt()`. LangGraph saves the state in PostgreSQL and stops. The next API request sends `Command(resume=reply)` with the same `thread_id`, and the graph continues. A test creates a new service object in the middle of a call to prove it.

**Are these really agents if one has no LLM?**
Each one has its own goal, reads the state, and chooses the next step. The Decision Agent uses rules on purpose, because a booking must be correct and repeatable. The LLM is used where language is unclear.

**What if two customers want the last slot at the same time?**
Both may see it as free. Both try to insert, and the unique constraint on technician, date and slot allows only one. The other gets an `IntegrityError` inside a savepoint, tries the next technician, and otherwise gets alternatives. `test_two_customers_race_for_the_last_slot` checks this with six threads.

**Why not only check in Python first?**
Between the check and the insert, another request can take the slot. Only the database sees all requests.

**What happens in case 3, step by step?**
Pressing 1 sets the visit to `confirmed`, but the schedule row stays `held`. "I will not be home" is read by the Calling Agent, because every reply goes there first. It sets the visit to `needs_clarification` and asks: cancel or reschedule?

**How do you stop invented prices?**
Three steps. The question must name a job in the price list. The model may use only the retrieved documents and must name a source. An amount that is not in the documents is rejected.

**Similarity was high for the unknown price. Why did it still refuse?**
Similarity means "about the same topic", not "contains the answer". That is why there is a separate check for prices.

**What if Gemini is wrong or down?**
Pydantic checks the output. There is one retry, then the offline rules. Emergency words, opt-out and vague times are always checked by rules too.

**Why MongoDB as well? PostgreSQL has JSONB.**
True, JSONB would work, and one database is simpler to run. The assignment asks for both, and the split is reasonable: transcripts have a flexible shape, grow quickly, and need no joins. Bookings also keep working if MongoDB is down.

**What does "optimised" mean here?**
Customer times are fixed. Inside each slot, the code tries every arrangement of technicians (at most 6) and keeps the one with the most zone matches. It is the best answer for that goal, but it does not consider travel time.

**What are the offline embeddings?**
Words are hashed into a vector, and rare words count more (IDF). It matches words, not meaning. With a key, Gemini embeddings are used.

**Is the confidence number a probability?**
No. Offline it is a fixed score for each situation, and from Gemini it is the model's own estimate. Neither is calibrated.

**What would you improve first?**
Staff login, then real telephony with consent, then a test set of real Hindi and English replies to measure accuracy.

## Small changes to practise

- Change the retry time from 30 to 45 minutes (`config/settings.py`).
- Add a new price and ask for it.
- Add a new emergency word and a test for it.
- Remove the unique constraint, run `pytest`, see which tests fail, and put it back.
