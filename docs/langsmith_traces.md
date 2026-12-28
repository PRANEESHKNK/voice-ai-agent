# How to create the two LangSmith traces

No traces are included, because they need your own LangSmith account.

1. Sign in at https://smith.langchain.com and create an API key in **Settings > API Keys**.
2. In `.env`, set:
   ```
   LANGSMITH_TRACING=true
   LANGSMITH_API_KEY=your key
   ```
   For an EU account, also set `LANGSMITH_ENDPOINT=https://eu.api.smith.langchain.com`.
3. Add `GOOGLE_API_KEY` too, if you want the traces to show real Gemini calls.
4. From the project folder, run:
   ```
   python scripts/generate_traces.py --share
   ```
5. The script prints three public links:

| Trace | Use it as |
|---|---|
| 1 Successful call | The **successful** trace: confirm, 3 details, booking |
| 2 Escalated call - burning smell | The escalated path to a human |
| 3 Failed call - unknown customer | The **failed** trace: a real error from the Calling Agent, shown in red |

Submit 1 and 3, and add 2 if there is space. The assignment asks for one successful and one failed trace.

**`GraphInterrupt` is not a failure.** LangSmith may mark the `listen` node with it. It is how LangGraph pauses and waits for the customer. A reviewer may ask about this.

The links are public. The data is mock data, so this is safe here.

The dashboard also sends traces when tracing is on. There, each customer reply is one trace, and the **Threads** tab groups them by call.
