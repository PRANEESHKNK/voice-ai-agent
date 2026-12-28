# Voice AI Agent for a home appliance repair service

This system calls customers one day before a repair visit. It confirms the visit, collects the repair details in Hindi or English, answers questions from a small knowledge base, and builds the technician schedule. Unclear or unsafe cases go to a human.

It is a **text simulation with mock data**. It never makes a real phone call.

| Part | What it does | Technology |
|---|---|---|
| Three agents in one graph | Calling, Detail and Decision agents with routing and human handoff | LangGraph, LangChain, Gemini |
| Question answering | Answers only from the FAQ and price list | FAISS, embeddings |
| Business data | Visits, technicians, schedule, responses, opt-outs | PostgreSQL, SQLAlchemy |
| Conversation data | Transcripts, extracted JSON, decisions, escalations | MongoDB |
| Dashboard | Six pages, all connected to the API | React, TypeScript, Vite |
| Tracing | Every call and every node | LangSmith |

Results: **8 of 8 mandatory cases pass** ([full report](docs/test_results.md)), and all 119 automated tests pass.

![Flow diagram](docs/flow_diagram.png)

## Setup

You need Python 3.12 or newer, Node.js 22 or newer, and Docker.

**1. Start the databases**

```bash
docker compose up -d
```

No Docker? Install PostgreSQL 16 and MongoDB, create the user `voice` with the databases `voice_agent` and `voice_agent_test`, or change the addresses in `.env`.

**2. Start the backend**

```bash
python -m venv .venv
.venv\Scripts\activate            # Windows
# source .venv/bin/activate       # macOS or Linux
pip install -r backend/requirements.txt
copy .env.example .env            # Windows (macOS or Linux: cp .env.example .env)
cd backend
uvicorn app.main:app --reload
```

The first start creates the tables and loads the mock data. The API documentation is at http://localhost:8000/docs.

**3. Start the frontend** in a second terminal

```bash
cd frontend
npm install
npm run dev
```

Open http://localhost:5173.

### Environment variables (`.env`)

| Variable | Needed? | Meaning |
|---|---|---|
| `DATABASE_URL`, `MONGO_URL`, `MONGO_DATABASE` | Defaults work with Docker | Database addresses |
| `GOOGLE_API_KEY` | Optional | Gemini key. Without it, the offline rules are used |
| `LLM_MODE` | Optional | `auto`, `gemini` or `offline` |
| `GEMINI_MODEL`, `GEMINI_EMBEDDING_MODEL` | Optional | Model names |
| `LANGSMITH_TRACING`, `LANGSMITH_API_KEY`, `LANGSMITH_PROJECT` | For traces | See [LangSmith guide](docs/langsmith_traces.md) |

### Useful commands (run from the project folder, with the virtual environment active)

| Command | Purpose |
|---|---|
| `python scripts/run_test_cases.py` | Run the 8 cases and write `docs/test_results.md`. Add `--gemini` to use Gemini |
| `cd backend && pytest` | Run all tests |
| `python scripts/reset_demo.py` | Load fresh mock data for tomorrow |
| `python scripts/validate_jsonl.py` | Check the 10 training examples |
| `python scripts/generate_traces.py --share` | Create the LangSmith traces and their public links |

The mock visits are for the real "tomorrow". On a new day, reset the demo data first.

## The three agents

**1. Calling Agent** ([code](backend/app/agents/calling_agent.py)). Checks the do-not-call list, plays the greeting, and reads *every* reply first. This is why a customer can change their mind, ask a question, or opt out at any point. Every response is saved, including wrong keys and silence.

**2. Detail Agent** ([code](backend/app/agents/detail_agent.py)). Turns free text into JSON that Pydantic checks. It asks for one missing field at a time, and never fills a field that the customer did not mention. An emergency stops the routine flow.

**3. Decision Agent** ([code](backend/app/agents/decision_agent.py)). Books, moves or releases slots, fills free slots from the waiting list, and gives a one-line reason each time. It uses ordinary code, not an LLM, because a schedule must be correct every time.

Follow-up policies: no answer means a new call after 30 minutes, then a human after 3 attempts. Three invalid inputs, three unclear answers in a row, or a third request for a full slot also go to a human.

More detail: [architecture](docs/architecture.md) and [workflow](docs/workflow.md).

## Why two databases?

**PostgreSQL holds facts that must be correct.** Visits, technicians and slots are connected, and a booking changes several rows together. PostgreSQL gives us transactions, foreign keys and unique constraints. A wrong value here sends a technician to the wrong house.

**MongoDB holds the story of each call.** A transcript has any number of messages, the JSON may have missing fields, and every agent logs different information. One flexible document per call is easier to save and read than many joined tables. If MongoDB is down, bookings still work.

### No double booking

The rule is in the database, not only in Python:

```sql
UNIQUE (technician_id, visit_date, time_slot)          -- one job per technician and slot
FOREIGN KEY (technician_id, visit_date, time_slot)
  REFERENCES technician_availability                   -- only in slots the technician works
```

All slots are fixed two-hour blocks, so visits cannot overlap. A test lets six customers ask for the last free slot at the same moment: exactly one gets it, and the others keep their old slot.

### Tables

| Table | Content |
|---|---|
| `customers` | Name, mock phone number, zone, language |
| `technicians`, `technician_availability` | Three technicians and the slots they work |
| `appointments` | Visit, status, reason, problem, landmark, number of calls |
| `technician_schedule` | Who does which visit. `held` = reserved, `confirmed` = settled |
| `waiting_list` | Queue position and acceptable slots |
| `call_responses` | Every key, sentence or silence |
| `do_not_call` | Customers who opted out |

MongoDB collections: `call_transcripts`, `extracted_details`, `agent_decisions`, `human_escalations`, `execution_runs`.

### SQL: tomorrow's schedule by technician

```sql
SELECT t.name AS technician, COUNT(*) AS jobs,
       COUNT(*) FILTER (WHERE s.status = 'confirmed') AS confirmed,
       STRING_AGG(s.time_slot || ' ' || c.name, ', ' ORDER BY s.time_slot) AS visits
FROM technician_schedule s
JOIN technicians t  ON t.id = s.technician_id
JOIN appointments v ON v.id = s.appointment_id
JOIN customers c    ON c.id = v.customer_id
WHERE s.visit_date = CURRENT_DATE + 1
GROUP BY t.name ORDER BY t.name;
```

Real output after a few simulated calls:

```
  technician  | jobs | confirmed | visits
--------------+------+-----------+------------------------------------------------------------------------------
 Imran Sheikh |    3 |         0 | 10:00-12:00 Meena Iyer, 14:00-16:00 Lakshmi Nair, 16:00-18:00 Daniel Thomas
 Ravi Kumar   |    4 |         2 | 10:00-12:00 Asha Verma, 12:00-14:00 Harish Reddy, 14:00-16:00 Vikram Singh, ...
 Sunita Rao   |    4 |         1 | 10:00-12:00 Pooja Bansal, 12:00-14:00 Farah Khan, 14:00-16:00 Arjun Das, ...
```

Run all SQL queries, including a proof that a double booking fails:

```bash
docker compose cp scripts/queries.sql postgres:/tmp/q.sql
docker compose exec postgres psql -U voice voice_agent -f /tmp/q.sql
```

### MongoDB: cases sent to a human

```js
db.human_escalations.find(
  { status: "open" },
  { _id: 0, customer_name: 1, priority: 1, code: 1, reason: 1, held_slot: 1 }
).sort({ priority: -1, created_at: -1 })
```

One saved document (shortened):

```json
{
  "call_id": "8ddd5b45-3a75-459d-bb70-3e3311908c95",
  "customer_id": "C006", "customer_name": "Vikram Singh", "appointment_id": "A006",
  "code": "emergency", "priority": "urgent",
  "reason": "Possible safety risk reported: Machine has a burning smell.",
  "customer_words": "मशीन में से जलने की बदबू आ रही है",
  "details": { "appliance_problem": "Machine has a burning smell", "address_landmark": null, "language": "Hindi", "urgency": "urgent", "requires_human": true },
  "held_slot": "14:00-16:00", "status": "open"
}
```

Open the MongoDB shell with `docker compose exec mongo mongosh voice_agent` and paste the queries from [mongo_queries.js](scripts/mongo_queries.js).

## Gemini and the offline rules

With a key, Gemini understands each reply and returns structured output. If it fails, times out, or returns invalid data, the offline rules take over. The dashboard shows which engine is active.

Three checks always run beside Gemini: emergency words, "do not call me", and vague times. A model error therefore cannot hide an emergency or turn "after lunch, maybe" into a booking.

## Training examples

[`data/training_examples.jsonl`](data/training_examples.jsonl) has 10 examples in chat format: Hindi, English and Hindi in Latin letters, with normal, urgent, vague and incomplete replies. No model was trained. Three examples are used in the Gemini prompt.

## Limitations

- **Not tested with real Gemini or LangSmith accounts yet.** The client code was tested against local stand-in servers. Run `python scripts/run_test_cases.py --gemini` after you add a key.
- The offline rules cover common phrases of this scenario, not all Hindi or English. The offline embeddings match words, not deeper meaning.
- The voice buttons use the browser's speech functions. The microphone works mainly in Chrome and Edge.
- The agent can book only tomorrow. Other dates go to a human.
- There is no login. A real deployment needs staff accounts and access control.
- The "optimised" schedule improves technician zones inside each slot. It does not calculate travel times.

## Next steps

Real calls through Twilio or Exotel, staff login, automatic retry calls, travel-time planning, and more languages. See the [integration design](docs/integration_design.md).

## Project structure

```
backend/app/
  agents/      the three agents
  graph/       shared state and the LangGraph workflow
  rag/         embeddings, FAISS index, grounded answers
  services/    LLM chain, language rules, booking rules, calls, handoffs
  models/      PostgreSQL tables          schemas/  Pydantic models
  database/    connections and mock data  api/      REST endpoints
backend/tests/ 119 tests; scenarios.py holds the 8 mandatory cases
frontend/src/  dashboard pages
data/          mock data, FAQ, prices, training examples
docs/          design documents, test results, demo script
scripts/       test report, traces, demo reset, SQL and MongoDB queries
```

Built with the help of AI coding tools, as the assignment allows.
