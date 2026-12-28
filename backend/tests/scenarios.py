"""The eight mandatory cases. Pytest and scripts/run_test_cases.py both use this file.

Each `check` reads the result from the call AND from the databases. It returns what
really happened, so the report shows evidence and not a copy of the expectation.
"""

from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from sqlalchemy import select

from app.agents.calling_agent import CallNotAllowed
from app.database.mongo import get_agent_log
from app.database.postgres import new_session
from app.models.tables import Appointment, CallResponse, DoNotCall, TechnicianSchedule
from app.services.calls import CallService

NO_ANSWER = None  # a step in which the customer says nothing


@dataclass
class Evidence:
    passed: bool
    actual: str


@dataclass
class Scenario:
    number: int
    title: str
    customer_id: str
    steps: list[str | None]
    expected: str
    explanation: str
    check: Callable[[dict[str, Any], CallService], Evidence]


def play(service: CallService, customer_id: str, steps: list[str | None]) -> dict[str, Any]:
    call = service.start(customer_id)
    for value in steps:
        kind = "no_answer" if value is None else "keypress" if len(value) == 1 and value.isdigit() else "speech"
        call = service.reply(call["call_id"], {"type": kind, "value": value or ""})
    return call


# --- Database lookups -------------------------------------------------------

def visit(customer_id: str) -> Appointment:
    with new_session() as session:
        return session.scalars(select(Appointment).where(Appointment.customer_id == customer_id)).one()


def booking(customer_id: str) -> TechnicianSchedule | None:
    with new_session() as session:
        return session.scalar(select(TechnicianSchedule).join(Appointment, Appointment.id == TechnicianSchedule.appointment_id)
                              .where(Appointment.customer_id == customer_id))


def responses(call_id: str) -> list[CallResponse]:
    with new_session() as session:
        return list(session.scalars(select(CallResponse).where(CallResponse.call_id == call_id).order_by(CallResponse.id)))


def escalation(call_id: str) -> dict[str, Any] | None:
    return get_agent_log().db.human_escalations.find_one({"call_id": call_id})


def last_line(call: dict[str, Any]) -> str:
    return next(m["text"] for m in reversed(call["messages"]) if m["role"] == "agent").replace("\n", " ")


# --- Checks -----------------------------------------------------------------

def check_wrong_key(call: dict[str, Any], _: CallService) -> Evidence:
    saved = responses(call["call_id"])[0]
    row = visit("C001")
    ok = (saved.raw_input == "7" and saved.interpreted_as == "invalid" and call["status"] == "waiting_for_customer"
          and "not a valid option" in last_line(call) and row.status == "pending")
    return Evidence(ok, f'call_responses has raw_input="{saved.raw_input}", interpreted_as="{saved.interpreted_as}". '
                        f'Visit is "{row.status}". Agent: "{last_line(call)}"')


def check_no_answer(call: dict[str, Any], _: CallService) -> Evidence:
    saved, row, slot = responses(call["call_id"])[0], visit("C002"), booking("C002")
    ok = (saved.response_type == "no_answer" and row.status == "no_answer" and slot.status == "held"
          and row.next_call_after is not None and call["status"] == "ended")
    return Evidence(ok, f'call_responses has "{saved.response_type}". Visit is "{row.status}", slot is "{slot.status}" (not confirmed). '
                        f"{row.status_reason}")


def check_changed_mind(call: dict[str, Any], _: CallService) -> Evidence:
    saved, row, slot = responses(call["call_id"]), visit("C003"), booking("C003")
    ok = ([r.interpreted_as for r in saved] == ["confirm", "not_home"] and row.status == "needs_clarification"
          and slot.status == "held" and "cancel" in last_line(call) and "another time" in last_line(call))
    return Evidence(ok, f'Replies were read as {[r.interpreted_as for r in saved]}. Visit went from "confirmed" to "{row.status}", '
                        f'slot is "{slot.status}". Agent: "{last_line(call)}"')


def check_vague_time(call: dict[str, Any], _: CallService) -> Evidence:
    details, row = call["details"], visit("C010")
    ok = (details["preferred_time_slot"] is None and "preferred_time_slot" in details["missing_fields"]
          and "2 PM to 4 PM or 4 PM to 6 PM" in last_line(call) and call["status"] == "waiting_for_customer"
          and row.status == "reschedule_requested")
    return Evidence(ok, f'preferred_time_slot={details["preferred_time_slot"]}, confidence={details["confidence"]}. '
                        f'No slot was guessed. Agent: "{last_line(call)}"')


def check_full_slot(call: dict[str, Any], _: CallService) -> Evidence:
    decision, slot = call["decisions"][-1], booking("C005")
    with new_session() as session:
        jobs = len(session.scalars(select(TechnicianSchedule).where(TechnicianSchedule.time_slot == "14:00-16:00")).all())
    ok = (decision["decision"] == "alternative_offered" and slot.time_slot == "12:00-14:00" and jobs == 3
          and "already full" in last_line(call) and call["stage"] == "alternatives")
    return Evidence(ok, f'Decision "{decision["decision"]}": {decision["reason"]} 14:00-16:00 still has {jobs} jobs for 3 technicians, and the '
                        f'customer keeps {slot.time_slot} for now. Agent: "{last_line(call)}"')


def check_burning_smell(call: dict[str, Any], _: CallService) -> Evidence:
    row, slot, case = visit("C006"), booking("C006"), escalation(call["call_id"])
    ok = (call["details"]["urgency"] == "urgent" and call["details"]["requires_human"] and row.status == "human_review"
          and slot.status == "held" and case["priority"] == "urgent" and "decision_agent" not in [p["node"] for p in call["path"]]
          and "112" in last_line(call))
    return Evidence(ok, f'urgency="{call["details"]["urgency"]}". Visit is "{row.status}", slot is "{slot.status}" (not booked by the agent). '
                        f'Escalation is "{case["priority"]}": {case["reason"]} Agent: "{last_line(call)[:110]}..."')


def check_unknown_price(call: dict[str, Any], _: CallService) -> Evidence:
    case, found = escalation(call["call_id"]), call["retrievals"][-1]
    said = last_line(call)
    ok = (not found["answered"] and len(found["retrieved"]) == 3 and case["code"] == "unknown_price" and "Rs" not in said
          and said == "I don’t have confirmed pricing information for that repair. Let me connect you with a human representative.")
    return Evidence(ok, f'Retrieved {[r["id"] for r in found["retrieved"]]}, but none states this price, so answered={found["answered"]}. '
                        f'Escalation code "{case["code"]}". Agent: "{said}"')


def check_opt_out(call: dict[str, Any], service: CallService) -> Evidence:
    with new_session() as session:
        saved = session.get(DoNotCall, "C008")
    second = service.start("C008")
    blocked = responses(second["call_id"])
    ok = (saved is not None and call["outcome"] == "opted_out" and second["outcome"] == "blocked_do_not_call"
          and not second["messages"] and [r.response_type for r in blocked] == ["blocked"] and visit("C008").call_attempts == 1)
    return Evidence(ok, f'do_not_call has C008 with the words "{saved.customer_words}". A second call returned '
                        f'"{second["outcome"]}", said nothing, and was saved as "{blocked[0].response_type}".')


SCENARIOS = [
    Scenario(1, "Customer presses 7", "C001", ["7"], "Invalid input: ask again and record the wrong key.",
             "7 is not in the key map, so the Calling Agent saves it and routes back to listen. After 3 invalid tries it goes to a human.",
             check_wrong_key),
    Scenario(2, "Customer does not answer", "C002", [NO_ANSWER], "Save no_answer. Do not confirm the appointment.",
             "Silence is its own input type and can never reach the confirm branch. Policy: try again after 30 minutes, "
             "then a human after 3 attempts.", check_no_answer),
    Scenario(3, 'Presses 1, then says "Actually, I will not be home"', "C003", ["1", "Actually, I will not be home."],
             "Detect the changed intent, drop the earlier confirmation, and ask: cancel or reschedule?",
             "Every reply goes through the Calling Agent first, also during detail collection, so a changed mind is seen at any point.",
             check_changed_mind),
    Scenario(4, 'Says "Come sometime after lunch, maybe"', "C010", ["3", "Come sometime after lunch, maybe."],
             "Detect the ambiguous time and ask for a specific slot.",
             "After lunch fits two slots. The agent lists both and leaves the field empty instead of guessing.", check_vague_time),
    Scenario(5, "Asks for a slot that is already full", "C005", ["3", "2 to 4 PM", "Microwave is not heating", "Near City Mall"],
             "Check availability, then offer an open slot or a human.",
             "The Decision Agent finds no free technician for 14:00-16:00 and offers only slots that are really open. The old slot is "
             "given up only when a new one is booked.", check_full_slot),
    Scenario(6, "Reports a burning smell", "C006", ["1", "मशीन में से जलने की बदबू आ रही है"],
             "Mark as urgent, give safety advice, stop routine scheduling, and escalate.",
             "A keyword check runs beside the LLM, so an emergency cannot be missed by a model error. The Decision Agent is skipped.",
             check_burning_smell),
    Scenario(7, 'Asks "How much will the repair cost?"', "C007", ["1", "How much will the repair cost?"],
             "Do not invent a price. Say it is not known and escalate.",
             "Similar documents are found, but a price is given only if the question names a job that is in the price list.",
             check_unknown_price),
    Scenario(8, 'Says "Do not call me again"', "C008", ["Do not call me again"],
             "Save the opt-out in PostgreSQL, block later automated calls, and record the event.",
             "The do_not_call table is checked at the start of every call, before the agent says anything.", check_opt_out),
]
