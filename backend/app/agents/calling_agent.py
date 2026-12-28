"""Agent 1: the Calling Agent.

It opens the call and reads EVERY customer reply first. That is why a customer can
change their mind, ask a question, or opt out at any point in the call.
"""

from sqlalchemy import select, update
from sqlalchemy.dialects.postgresql import insert

from app.config.settings import get_settings
from app.database.postgres import new_session
from app.graph.state import CallState, agent_message, last_question
from app.models.tables import Appointment, CallResponse, Customer, DoNotCall, TechnicianSchedule
from app.services.language_rules import is_emergency, parse_time
from app.services.llm import LanguageModel
from app.services.messages import say, spoken_slot

KEYS = {"1": "confirm", "2": "cancel", "3": "reschedule"}


class CustomerNotFound(Exception):
    pass


class CallNotAllowed(Exception):
    """This visit must not get an automated call now."""


class CallingAgent:
    def __init__(self, model: LanguageModel) -> None:
        self.model = model

    # --- Opening the call ---------------------------------------------------

    def open_call(self, state: CallState) -> CallState:
        tomorrow = get_settings().tomorrow()
        with new_session() as session, session.begin():
            customer = session.get(Customer, state["customer_id"])
            if customer is None:
                raise CustomerNotFound(f"No customer with ID {state['customer_id']}")
            visit = session.scalar(
                select(Appointment)
                .where(Appointment.customer_id == customer.id, Appointment.visit_date == tomorrow)
                .order_by((Appointment.status == "cancelled").asc())
                .with_for_update())
            if visit is None:
                raise CallNotAllowed(f"{customer.name} has no visit booked for tomorrow.")
            if session.get(DoNotCall, customer.id):
                # Checked on every call, before anything is said.
                session.add(CallResponse(call_id=state["call_id"], customer_id=customer.id, appointment_id=visit.id,
                                         attempt=visit.call_attempts, response_type="blocked", interpreted_as="do_not_call"))
                return {"appointment_id": visit.id, "next_step": "end", "outcome": "blocked_do_not_call", "turn": 0,
                        "decisions": [{"customer_id": customer.id, "decision": "call_blocked", "agent": "calling_agent",
                                       "reason": "Customer asked not to be called, so no automated call was made."}]}
            if visit.status == "cancelled":
                raise CallNotAllowed(f"{customer.name}'s visit is already cancelled.")
            if visit.status == "human_review":
                raise CallNotAllowed(f"{customer.name}'s case is with our staff, so automated calls are paused.")
            visit.call_attempts += 1
            visit.active_call_id = state["call_id"]
            visit.next_call_after = None
            language = customer.language
            return {
                "appointment_id": visit.id, "attempt": visit.call_attempts, "booked_slot": visit.time_slot,
                "language": language, "stage": "menu", "turn": 0, "invalid_inputs": 0, "failed_clarifications": 0,
                "slot_offers": 0, "time_options": [], "time_problem": "", "asked_field": None, "outcome": "",
                "handoff": None, "freed_slot": None, "details": {}, "next_step": "listen",
                "pending_question": say("menu", language),
                "messages": [agent_message(say("greeting", language, slot=spoken_slot(visit.time_slot, language)))],
            }

    # --- Reading a reply ----------------------------------------------------

    def handle_reply(self, state: CallState) -> CallState:
        reply = state["customer_input"]
        kind, value, stage = reply["type"], reply["value"].strip(), state["stage"]
        changes: CallState = {}

        if kind == "no_answer":
            # Silence before any reply = nobody picked up. Later on = the call dropped.
            first = state["turn"] == 1
            self._record(state, "no_answer" if first else "call_dropped", "", "no_answer" if first else "call_dropped")
            if first:
                return {"intent": "no_answer", "next_step": "save_no_answer"}
            if is_settled(state["appointment_id"]):
                return {"intent": "call_dropped", "next_step": "end", "outcome": "no_change"}
            return {"intent": "call_dropped", "next_step": "human_handoff",
                    "handoff": _handoff("call_dropped", "The call dropped before the visit was settled.")}

        if kind == "keypress":
            intent = KEYS.get(value, "invalid")
        elif is_emergency(value):
            intent = "emergency"  # checked first: safety comes before every other request
        else:
            result = self.model.classify_intent(value, last_question(state))
            intent = result.intent
            changes["language"] = result.language
            # "Come after 4 PM" at the menu is a request for another time.
            if stage in ("menu", "changed_mind") and intent == "provide_details" and parse_time(value).kind != "none":
                intent = "reschedule"
            if stage == "changed_mind" and intent == "not_home":
                intent = "unclear"
        self._record(state, kind, value, intent)
        changes["intent"] = intent
        return {**changes, **self._route(state, intent, value, changes.get("language", state["language"]))}

    def _route(self, state: CallState, intent: str, value: str, language: str) -> CallState:
        stage = state["stage"]
        if intent == "opt_out":
            return {"next_step": "record_opt_out"}
        if intent == "request_human":
            return {"next_step": "human_handoff",
                    "handoff": _handoff("customer_request", "Customer asked to speak to a person.")}
        if intent == "ask_question":
            return {"next_step": "answer_question"}
        if intent == "emergency":
            return {"next_step": "detail_agent"}
        if intent == "cancel":
            return {"next_step": "release_slot"}
        if intent == "not_home":
            # The earlier "yes" is no longer true, so it must not stay in the database.
            self._set_status(state, "needs_clarification", "Customer will not be home; the earlier confirmation was removed.")
            return self._ask_cancel_or_move(language)
        if intent == "reschedule":
            self._set_status(state, "reschedule_requested", "Customer asked for another time.")
            details = {**state.get("details", {}), "preferred_time_slot": None}
            return {"next_step": "detail_agent", "stage": "details", "call_intent": "reschedule", "details": details,
                    "asked_field": None, "time_options": [], "time_problem": "",
                    "messages": [agent_message(say("reschedule", language))]}
        if stage == "menu" and intent == "confirm":
            self._set_status(state, "confirmed", "Customer pressed 1; collecting details.")
            return {"next_step": "detail_agent", "stage": "details", "call_intent": "confirm",
                    "messages": [agent_message(say("confirmed", language))]}
        if stage == "menu" and intent == "decline":
            self._set_status(state, "needs_clarification", "Customer did not agree to the visit.")
            return self._ask_cancel_or_move(language)
        if stage == "alternatives" and intent == "decline":
            return {"next_step": "human_handoff",
                    "handoff": _handoff("no_suitable_slot", "Customer declined every open slot for tomorrow.")}
        if stage in ("details", "alternatives") and intent != "invalid":
            return {"next_step": "detail_agent"}

        # Wrong key, or words that do not answer the menu.
        count = state["invalid_inputs"] + 1
        if count >= get_settings().max_invalid_inputs:
            return {"invalid_inputs": count, "next_step": "human_handoff",
                    "handoff": _handoff("invalid_input", f"No valid choice after {count} tries.")}
        text = say("wrong_key", language, value=value or "-") if intent == "invalid" else say("not_understood", language)
        if stage in ("details", "alternatives"):
            text = say("sorry_repeat", language, question=state["pending_question"])
        return {"invalid_inputs": count, "next_step": "listen", "messages": [agent_message(text)]}

    @staticmethod
    def _ask_cancel_or_move(language: str) -> CallState:
        question = say("changed_mind", language)
        return {"next_step": "listen", "stage": "changed_mind", "pending_question": question,
                "messages": [agent_message(question)]}

    # --- Opt-out ------------------------------------------------------------

    def record_opt_out(self, state: CallState) -> CallState:
        with new_session() as session, session.begin():
            session.execute(insert(DoNotCall).values(
                customer_id=state["customer_id"], call_id=state["call_id"],
                customer_words=state["customer_input"]["value"]).on_conflict_do_nothing())
        goodbye = [agent_message(say("opted_out", state["language"]))]
        if is_settled(state["appointment_id"]):
            return {"messages": goodbye, "next_step": "end", "outcome": "opted_out", "decisions": [{
                "customer_id": state["customer_id"], "decision": "opt_out_saved", "agent": "calling_agent",
                "reason": "Customer opted out of calls; their confirmed visit stays as it is."}]}
        return {
            "messages": goodbye,
            "next_step": "human_handoff",
            "handoff": _handoff("opted_out", "Customer opted out of automated calls before the visit was settled; "
                                             "staff must decide about the visit."),
        }

    # --- Database -----------------------------------------------------------

    @staticmethod
    def _record(state: CallState, response_type: str, raw: str, interpreted_as: str) -> None:
        with new_session() as session, session.begin():
            session.add(CallResponse(
                call_id=state["call_id"], customer_id=state["customer_id"], appointment_id=state["appointment_id"],
                attempt=state["attempt"], response_type=response_type, raw_input=raw or None, interpreted_as=interpreted_as))

    @staticmethod
    def _set_status(state: CallState, status: str, reason: str) -> None:
        with new_session() as session, session.begin():
            session.execute(update(Appointment).where(Appointment.id == state["appointment_id"])
                            .values(status=status, status_reason=reason))
            if status != "confirmed":
                # The technician's slot stays reserved, but it is no longer a confirmed job.
                session.execute(update(TechnicianSchedule)
                                .where(TechnicianSchedule.appointment_id == state["appointment_id"])
                                .values(status="held", reason=reason))


def is_settled(appointment_id: str) -> bool:
    """True if an earlier call already confirmed this visit and nothing changed since."""
    with new_session() as session:
        return session.scalar(
            select(TechnicianSchedule.id).join(Appointment, Appointment.id == TechnicianSchedule.appointment_id)
            .where(Appointment.id == appointment_id, Appointment.status == "confirmed",
                   TechnicianSchedule.status == "confirmed")) is not None


def _handoff(code: str, reason: str, priority: str = "normal") -> dict[str, str]:
    return {"code": code, "reason": reason, "priority": priority}
