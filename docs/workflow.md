# LangGraph workflow

The code is in [`backend/app/graph/workflow.py`](../backend/app/graph/workflow.py). The dashboard draws the compiled graph and highlights the path of each call.

```mermaid
flowchart TD
  S([START]) --> CA["Calling Agent"]
  CA -->|"greeting, wrong key, changed mind"| L["listen<br/>(pause for the customer)"]
  L --> CA
  CA -->|no answer| NA["save_no_answer"]
  CA -->|"press 2"| RS["release_slot"]
  CA -->|"press 1 or 3, or details"| DA["Detail Agent"]
  CA -->|question| Q["answer_question (RAG)"]
  CA -->|"do not call me"| O["record_opt_out"]
  CA -->|"asks for a person, 3 invalid inputs"| H["human_handoff"]
  CA -->|"already opted out"| E([END])
  Q -->|answered| L
  Q -->|not in the knowledge base| H
  DA -->|missing or vague| C["clarification"]
  C --> L
  DA -->|"urgent, unclear, other date"| H
  DA -->|complete| DE["Decision Agent"]
  RS --> DE
  DE -->|slot is full| A["offer_alternative"]
  A --> L
  DE -->|no slot agreed| H
  DE -->|decided| SG["schedule_generation"]
  NA -->|attempts 1 and 2| E
  NA -->|attempt 3| H
  O --> H
  O -->|visit already settled| E
  H --> E
  SG --> E
```

Two rare edges are left out: `release_slot` goes straight to `schedule_generation` if no slot was held, and "Build schedule" starts the graph at the Decision Agent.

## State

`CallState` is a typed dictionary. The most important fields:

| Field | Use |
|---|---|
| `stage` | Where the conversation is: `menu`, `details`, `changed_mind` or `alternatives` |
| `details` | The extracted JSON |
| `next_step` | The agent's routing choice. The graph allows only the edges listed for that node |
| `handoff` | Code, reason and priority for the staff |
| `messages`, `decisions`, `path` | Append-only history (`Annotated[list, add]`) |

## Statuses of a visit

`pending` → `confirmed`, `reschedule_requested`, `needs_clarification`, `no_answer`, `cancelled` or `human_review`.

A visit is final only when it is `confirmed` **and** its row in `technician_schedule` is `confirmed`. Pressing 1 sets the first one. The Decision Agent sets the second one after the details are complete.
