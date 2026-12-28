"""Agent 3: the Decision Agent.

It turns a finished conversation into a booking decision and gives a one-line reason.
The rules are ordinary code on purpose: a schedule must be correct every time, and
every decision must be easy to explain.
"""

from typing import Any

from sqlalchemy import select, update

from app.config.settings import get_settings
from app.database.mongo import AgentLog
from app.database.postgres import new_session
from app.graph.state import CallState, agent_message
from app.models.tables import Appointment, Customer, TechnicianSchedule
from app.services import scheduling
from app.services.messages import say, spoken_options, spoken_slot


class DecisionAgent:
    def __init__(self, log: AgentLog) -> None:
        self.log = log

    def _decide(self, customer_id: str, decision: str, reason: str, **extra: Any) -> dict[str, Any]:
        record = {"customer_id": customer_id, "decision": decision, "reason": reason, "agent": "decision_agent",
                  **{k: v for k, v in extra.items() if v is not None}}
        self.log.insert("agent_decisions", record)
        return record

    # --- After one call -----------------------------------------------------

    def decide_call(self, state: CallState) -> CallState:
        if state.get("freed_slot"):
            return self._after_cancellation(state)
        return self._assign(state)

    def _assign(self, state: CallState) -> CallState:
        details, language = state["details"], state["language"]
        slot, customer_id, call_id = details["preferred_time_slot"], state["customer_id"], state["call_id"]
        same_slot = slot == state["booked_slot"]
        reason = ("Customer confirmed and the technician is available." if same_slot
                  else f"Customer asked for {slot} and a technician is free then.")
        result = scheduling.book(state["appointment_id"], slot, reason)

        if result.booked:
            with new_session() as session, session.begin():
                session.execute(update(Appointment).where(Appointment.id == state["appointment_id"]).values(
                    appliance_problem=details["appliance_problem"], address_landmark=details["address_landmark"]))
            decisions = [self._decide(customer_id, "assigned", reason, technician_id=result.technician_id,
                                      time_slot=slot, call_id=call_id)]
            if result.released:
                decisions.append(self._fill(result.released, call_id))
            return {
                "decisions": decisions, "next_step": "schedule_generation", "outcome": "confirmed" if same_slot else "rescheduled",
                "messages": [agent_message(say("booked", language, technician=result.technician_name or "",
                                               slot=spoken_slot(slot, language)))],
            }

        offers = state["slot_offers"] + 1
        if not result.alternatives or offers > get_settings().max_slot_offers:
            return {"next_step": "human_handoff", "slot_offers": offers, "handoff": {
                "code": "no_suitable_slot", "priority": "normal", "reason": f"{slot} is full and no other slot was agreed."}}
        decision = self._decide(customer_id, "alternative_offered",
                                f"{slot} is full, so the open slots were offered instead.", time_slot=slot, call_id=call_id)
        return {"decisions": [decision], "next_step": "offer_alternative", "slot_offers": offers,
                "time_options": result.alternatives}

    def _after_cancellation(self, state: CallState) -> CallState:
        freed = scheduling.FreeSlot(**state["freed_slot"])  # type: ignore[arg-type]
        released = self._decide(state["customer_id"], "slot_released", "Customer cancelled, so the technician's slot is free again.",
                                technician_id=freed.technician_id, time_slot=freed.time_slot, call_id=state["call_id"])
        return {"decisions": [released, self._fill(freed, state["call_id"])], "next_step": "schedule_generation",
                "freed_slot": None}

    def _fill(self, slot: scheduling.FreeSlot, call_id: str | None = None) -> dict[str, Any]:
        fill = scheduling.fill_from_waiting_list(slot)
        if fill is None:
            return self._decide("-", "slot_left_open", f"Nobody on the waiting list can take {slot.time_slot}.",
                                technician_id=slot.technician_id, time_slot=slot.time_slot, call_id=call_id)
        return self._decide(fill.customer_id, "waiting_list_assigned",
                            f"{fill.customer_name} is first in the queue for {slot.time_slot}; held until they confirm.",
                            technician_id=slot.technician_id, time_slot=slot.time_slot, call_id=call_id)

    def offer_alternative(self, state: CallState) -> CallState:
        language = state["language"]
        full_slot = state["details"]["preferred_time_slot"]
        details = {**state["details"], "preferred_time_slot": None, "missing_fields": ["preferred_time_slot"]}
        question = say("slot_full", language, slot=spoken_slot(full_slot, language),
                       options=spoken_options(state["time_options"], language))
        return {"stage": "alternatives", "asked_field": "preferred_time_slot", "details": details, "time_problem": "",
                "pending_question": question, "messages": [agent_message(question)]}

    # --- Human handoff ------------------------------------------------------

    def hand_off(self, state: CallState) -> CallState:
        """Pause the visit, keep its slot on hold, and put the case in the staff queue."""
        handoff = state["handoff"] or {"code": "unknown", "reason": "Needs a person.", "priority": "normal"}
        with new_session() as session, session.begin():
            visit = session.get_one(Appointment, state["appointment_id"], with_for_update=True)
            visit.status, visit.status_reason = "human_review", handoff["reason"]
            details = state.get("details") or {}
            visit.appliance_problem = details.get("appliance_problem") or visit.appliance_problem
            visit.address_landmark = details.get("address_landmark") or visit.address_landmark
            session.execute(update(TechnicianSchedule).where(TechnicianSchedule.appointment_id == visit.id)
                            .values(status="held", reason=f"On hold for staff: {handoff['reason']}"))
            customer = visit.customer
            escalation = {
                "call_id": state["call_id"], "customer_id": customer.id, "customer_name": customer.name, "phone": customer.phone,
                "appointment_id": visit.id, "appliance": visit.appliance, "held_slot": visit.time_slot, **handoff,
                "details": details, "customer_words": state["customer_input"]["value"], "status": "open",
            }
        self.log.insert("human_escalations", escalation)
        decision = self._decide(state["customer_id"], "human_handoff", handoff["reason"], call_id=state["call_id"],
                                priority=handoff["priority"])
        text = {"emergency": "emergency", "unknown_price": "no_price", "unknown_answer": "no_answer_found"}.get(handoff["code"], "handoff")
        silent = handoff["code"] in ("call_dropped", "opted_out", "no_answer_limit")
        return {"decisions": [decision], "outcome": "opted_out" if handoff["code"] == "opted_out" else "human_handoff",
                "messages": [] if silent else [agent_message(say(text, state["language"]))]}

    # --- The whole schedule -------------------------------------------------

    def decide_all(self) -> CallState:
        """Review every visit for tomorrow, fill open slots, and improve the technician plan."""
        tomorrow = get_settings().tomorrow()
        with new_session() as session:
            open_slots = [slot for slot, _ in scheduling.find_free_slots(session, tomorrow)]
        decisions = [self._fill(slot) for slot in open_slots]
        moves = scheduling.optimise_technicians(tomorrow)

        with new_session() as session:
            rows = session.execute(
                select(Appointment, Customer, TechnicianSchedule)
                .join(Customer, Customer.id == Appointment.customer_id)
                .outerjoin(TechnicianSchedule, TechnicianSchedule.appointment_id == Appointment.id)
                .where(Appointment.visit_date == tomorrow).order_by(Appointment.time_slot, Appointment.id)).all()
        for visit, customer, booking in rows:
            decision, reason = self._review(visit, booking)
            decisions.append(self._decide(
                customer.id, decision, reason, technician_id=booking.technician_id if booking else None,
                time_slot=booking.time_slot if booking else None))
        decisions += [self._decide("-", "technician_changed", note) for note in moves]
        return {"decisions": decisions, "next_step": "schedule_generation", "outcome": "schedule_built"}

    @staticmethod
    def _review(visit: Appointment, booking: TechnicianSchedule | None) -> tuple[str, str]:
        if visit.status == "cancelled":
            return "cancelled", visit.status_reason or "Customer cancelled the visit."
        if visit.status == "human_review":
            return "human_handoff", visit.status_reason or "Staff must decide."
        if booking and booking.status == "confirmed" and visit.status == "confirmed":
            return "assigned", booking.reason or "Customer confirmed and the technician is available."
        if visit.status == "no_answer":
            return "held", f"No answer after {visit.call_attempts} call(s); the slot is held but not confirmed."
        if visit.status == "pending":
            return "held", "Customer has not been reached yet; the slot is held but not confirmed."
        return "held", "The call did not finish, so the slot is held but not confirmed."
