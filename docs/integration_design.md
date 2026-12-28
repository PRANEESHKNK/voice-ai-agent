# Integration design: connecting to an existing booking platform

The booking platform stays the **owner of visits**. The voice agent keeps its own copy, talks to customers, and sends results back.

```mermaid
flowchart LR
  BP["Booking platform"] -->|"1. visit webhooks"| IN["Webhook receiver<br/>+ inbox table"]
  IN --> AG["Voice agent<br/>(LangGraph)"]
  AG <-->|"2. call events"| TEL["Twilio or Exotel<br/>(future)"]
  AG --> OB["Outbox table<br/>+ delivery worker"]
  AG -->|"4. new case"| HD["Staff help desk"]
  OB -->|"after 5 failures"| HD
  OB -->|"3. PATCH visit"| BP
```

| Direction | Endpoint | Purpose |
|---|---|---|
| Platform → agent | `POST /webhooks/bookings` | `visit.created`, `visit.changed`, `visit.cancelled` |
| Agent → platform | `GET /visits?date=`, `GET /technicians/availability?date=` | Nightly full sync, which repairs missed webhooks |
| Agent → platform | `PATCH /visits/{id}` | Confirmed, cancelled or moved, with slot, problem and landmark |
| Telephony → agent | `POST /webhooks/calls` | `answered`, `no-answer`, `key-pressed`, `speech`, `completed` |
| Agent → help desk | `POST /cases` | Human escalation with reason, priority and transcript link |

**Authentication.** OAuth 2.0 client credentials for API calls. Webhooks carry an HMAC signature and a timestamp; anything older than 5 minutes is refused. Secrets stay in a secret manager. All traffic uses HTTPS.

**Tables to add.** `external_refs` (our ID, platform ID, platform version), `webhook_inbox` (event ID as primary key), `outbox` (payload, status, attempts, next try). The current tables stay the same.

**Idempotency.** An event ID can be stored only once, so a repeated webhook does nothing. Each `PATCH` sends an `Idempotency-Key`. For calls, the key is call ID plus event number.

**Appointment updates.** The booking and its outbox row are saved in one transaction, so an update is never lost. The `PATCH` includes the version we know (`If-Match`). If the platform has a newer version (409 or 412), we load it again, and staff decide if the slots conflict.

**Retries.** On a timeout, 429 or 5xx: wait 1, 2, 4, 8, then 16 minutes with a random extra delay. Other 4xx errors are not repeated. After 5 failures, the row goes to the failed list and staff get an alert.

| Failure | Result |
|---|---|
| Platform is down | Calls continue on our copy. Updates wait in the outbox |
| Telephony is down | No call is made and no visit changes. The call is planned again |
| Call drops in the middle | The visit is not confirmed. It goes to staff |
| Agent or model error | The slot stays on hold. The case goes to staff |

**Telephony (future).** Twilio or Exotel turns key presses and speech into the same three inputs the simulator uses (`keypress`, `speech`, `no_answer`), so the graph does not change. Before going live: call only numbers whose owners agreed, respect calling hours and the national do-not-disturb rules, and check `do_not_call` before every call.
