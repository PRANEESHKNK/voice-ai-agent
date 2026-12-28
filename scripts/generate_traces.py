"""Create the LangSmith traces for the submission.

    python scripts/generate_traces.py           # create the traces
    python scripts/generate_traces.py --share   # also make public links

Needs LANGSMITH_TRACING=true and LANGSMITH_API_KEY in .env. It resets the demo data.
Each trace holds one complete call: every graph run, node, model call and retrieval.
"""

import sys

import _setup  # noqa: F401

from langsmith import Client, trace

from app.config.settings import get_settings
from app.database.seed import reset_demo
from app.services.calls import get_call_service

settings = get_settings()
if not settings.tracing_ready:
    sys.exit("Set LANGSMITH_TRACING=true and LANGSMITH_API_KEY in .env first. No traces were created.")

CALLS = [
    ("1 Successful call", "C001", ["1", "My washing machine is not draining", "Near City Mall", "yes"]),
    ("2 Escalated call - burning smell", "C006", ["1", "मशीन में से जलने की बदबू आ रही है"]),
    # This customer does not exist, so the Calling Agent raises a real error (red in LangSmith).
    ("3 Failed call - unknown customer", "C999", []),
]

reset_demo()
service, client = get_call_service(), Client()
run_ids = []
for name, customer_id, steps in CALLS:
    try:
        with trace(name, inputs={"customer_id": customer_id, "steps": steps}, client=client,
                   project_name=settings.langsmith_project, tags=["submission"]) as run:
            run_ids.append((name, run.id))
            call = service.start(customer_id)
            for value in steps:
                call = service.reply(call["call_id"], {"type": "keypress" if value.isdigit() else "speech", "value": value})
            run.end(outputs={"outcome": call["outcome"], "details": call["details"], "handoff": call["handoff"]})
        print(f"{name}: {call['outcome']}")
    except Exception as problem:
        print(f"{name}: failed on purpose with {type(problem).__name__}")
client.flush()

print(f"\nOpen https://smith.langchain.com and choose the project '{settings.langsmith_project}'.")
if "--share" in sys.argv:
    print("Public links (anyone with the link can see the trace):")
    for name, run_id in run_ids:
        print(f"  {name}: {client.share_run(run_id)}")
