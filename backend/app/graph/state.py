"""The shared state that travels through the graph.

Fields with `add` are append-only: a node returns only its new items.
"""

from operator import add
from typing import Annotated, Any, Literal, TypedDict

from app.schemas.details import DetailField, Language

# Where the conversation is. It tells the Calling Agent how to read the next reply.
Stage = Literal["menu", "details", "changed_mind", "alternatives"]

# Every node that an agent may route to. "end" finishes the run.
NextStep = Literal[
    "listen", "save_no_answer", "release_slot", "record_opt_out", "answer_question", "detail_agent",
    "clarification", "decision_agent", "offer_alternative", "human_handoff", "schedule_generation", "end",
]


class CustomerInput(TypedDict):
    type: Literal["keypress", "speech", "no_answer"]
    value: str


class CallState(TypedDict, total=False):
    # Set when the run starts
    mode: Literal["call", "schedule"]   # one phone call, or building the whole schedule
    call_id: str
    customer_id: str

    # Set by the Calling Agent when the call opens
    appointment_id: str
    attempt: int
    booked_slot: str

    # Conversation
    stage: Stage
    language: Language
    customer_input: CustomerInput
    turn: int
    intent: str
    invalid_inputs: int
    pending_question: str               # repeated after an FAQ answer or an unclear reply

    # Detail collection
    call_intent: Literal["confirm", "reschedule"]
    details: dict[str, Any]             # the CustomerDetails JSON
    asked_field: DetailField | None
    time_options: list[str]             # slots that are possible after a vague or full answer
    time_problem: Literal["", "ambiguous", "closed"]
    failed_clarifications: int
    slot_offers: int

    # Routing and results
    next_step: NextStep
    freed_slot: dict[str, Any] | None
    handoff: dict[str, Any] | None      # {"code", "reason", "priority"}
    outcome: str                        # how the call ended; empty while it is running
    schedule: dict[str, Any]

    # Append-only history
    messages: Annotated[list[dict[str, Any]], add]
    decisions: Annotated[list[dict[str, Any]], add]
    path: Annotated[list[dict[str, Any]], add]
    retrievals: Annotated[list[dict[str, Any]], add]


def agent_message(text: str) -> dict[str, Any]:
    return {"role": "agent", "text": text}


def last_question(state: CallState) -> str:
    """The agent's latest line. It gives the language model context for a reply."""
    return next((m["text"] for m in reversed(state.get("messages", [])) if m["role"] == "agent"), "")
