# Architecture

```mermaid
flowchart LR
  UI["React dashboard"] -->|REST| API["FastAPI"]
  API --> G["LangGraph workflow"]
  G --> CA["Calling Agent"]
  G --> DA["Detail Agent"]
  G --> DE["Decision Agent"]
  CA --> LLM["LangChain<br/>Gemini, then offline rules"]
  DA --> LLM
  G --> RAG["Knowledge base<br/>FAISS"]
  DE --> SCH["Booking rules<br/>SQL transactions"]
  SCH --> PG[("PostgreSQL")]
  CA --> PG
  G -->|paused calls| PG
  G -->|transcripts, JSON, decisions| MG[("MongoDB")]
  G -.->|traces| LS["LangSmith"]
```

## Main decisions

| Decision | Reason | What it costs |
|---|---|---|
| One graph run is one call. `interrupt()` pauses it until the customer replies | This is LangGraph's own way to wait for a person | Code before an `interrupt()` in the same node would run twice, so `listen` contains only the interrupt |
| Paused calls are stored in PostgreSQL (checkpointer) | A call survives a server restart | Extra tables made by LangGraph |
| The Calling Agent reads every reply first | A customer can opt out or change their mind at any point | One more model call per reply |
| The Decision Agent has no LLM | Bookings must be correct, repeatable and easy to explain | New rules need code |
| The database prevents double booking | Python checks alone fail when two requests arrive together | We must handle the constraint error and try the next technician |
| Offline rules beside Gemini | The demo works without a key, and safety does not depend on a model | Rules need care for each language |
| The old slot is released only after the new one is booked | A customer never loses both slots | A slot is held slightly longer |

## Understanding a reply

```
reply -> prompt | Gemini.with_structured_output(Pydantic model)
           | one retry
           | fallback: offline rules
      -> safety checks (emergency, opt-out, vague time)
      -> validated object
```

## Answering a question (RAG)

1. Embed the question and get the 3 closest documents from FAISS.
2. For a price question, the question must name a job in the price list. "Washing machine repair" is *similar* to "drum belt replacement", but it is not the same job, so similarity alone is not enough.
3. The answer may use only those documents and must name its source.
4. If an answer contains an amount that is not in the documents, it is rejected.
5. No confirmed answer means a human handoff.

## Failure handling

| Failure | What happens |
|---|---|
| Gemini error, timeout or invalid JSON | One retry, then the offline rules. A warning is logged |
| PostgreSQL is down | The API returns 503 with a clear message. Nothing is half-saved |
| MongoDB is down | The call and the booking still work. Logs are missing, and the health check shows it |
| A node crashes | The visit goes to `human_review`, the error is saved in `execution_runs`, and LangSmith shows it |
| Double click or two browser tabs | One reply at a time per call. Only the newest call may change a visit |
