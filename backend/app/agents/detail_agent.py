"""Agent 2: the Detail Collection Agent.

It turns free text in Hindi or English into the CustomerDetails JSON, and asks for
whatever is still missing, one question at a time.
"""

from app.config.settings import TIME_SLOTS, get_settings
from app.database.mongo import AgentLog
from app.graph.state import CallState, agent_message, last_question
from app.schemas.details import DETAIL_FIELDS, CustomerDetails, DetailField
from app.services.language_rules import parse_time
from app.services.llm import LanguageModel
from app.services.messages import say, spoken_options, spoken_slot

LOW_CONFIDENCE = 0.4


class DetailAgent:
    def __init__(self, model: LanguageModel, log: AgentLog) -> None:
        self.model = model
        self.log = log

    def collect(self, state: CallState) -> CallState:
        """Read the latest reply, update the JSON, and choose the next step."""
        details = CustomerDetails(**{"customer_id": state["customer_id"], **state.get("details", {})})
        details.language = state["language"]
        reply, asked = state["customer_input"], state.get("asked_field")
        changes: CallState = {}

        if reply["type"] == "speech":
            before = [getattr(details, f) for f in DETAIL_FIELDS]
            changes = self._read_speech(state, details, reply["value"], asked)
            details.missing_fields = [f for f in DETAIL_FIELDS if getattr(details, f) is None]
            # Count only replies that brought nothing new.
            progress = [getattr(details, f) for f in DETAIL_FIELDS] != before
            changes["failed_clarifications"] = 0 if progress or asked is None else state["failed_clarifications"] + 1
        else:
            details.missing_fields = [f for f in DETAIL_FIELDS if getattr(details, f) is None]

        handoff = changes.get("handoff")
        if not handoff and changes.get("failed_clarifications", 0) > get_settings().max_failed_clarifications:
            missing = ", ".join(f.replace("_", " ") for f in details.missing_fields)
            handoff = {"code": "unclear_details", "priority": "normal",
                       "reason": f"Could not get a clear answer for: {missing}."}
        if not handoff and not details.missing_fields and details.confidence < LOW_CONFIDENCE:
            handoff = {"code": "low_confidence", "priority": "normal", "reason": "The extracted details are too uncertain to use."}

        details.requires_human = handoff is not None
        data = details.model_dump()
        self.log.save_for_call("extracted_details", state["call_id"], {**data, "engine": self.model.last_engine})
        next_step = "human_handoff" if handoff else "clarification" if details.missing_fields else "decision_agent"
        return {**changes, "details": data, "handoff": handoff, "next_step": next_step}

    def _read_speech(self, state: CallState, details: CustomerDetails, text: str, asked: DetailField | None) -> CallState:
        if (asked == "preferred_time_slot" and state["intent"] == "confirm"
                and parse_time(text, bare_number_is_time=True).kind == "none"):
            # "Yes, that is fine": the customer accepts the slot that we just named.
            named = state["time_options"] if state["stage"] == "alternatives" else []
            if not named and state["call_intent"] == "confirm" and not state["time_problem"]:
                named = [state["booked_slot"]]
            if len(named) == 1:
                details.preferred_time_slot, details.confidence = named[0], 0.95
                return {"time_options": [], "time_problem": ""}

        if asked == "preferred_time_slot" and state["intent"] == "decline" and state["call_intent"] == "confirm":
            # "No" to the booked time: ask which other slot suits them.
            others = [slot for slot in TIME_SLOTS if slot != state["booked_slot"]]
            return {"time_options": others, "time_problem": "ambiguous"}

        found = self.model.extract_details(text, last_question(state), asked)
        details.language = found.language
        details.confidence = round(found.confidence, 2)
        details.appliance_problem = found.appliance_problem or details.appliance_problem
        details.address_landmark = found.address_landmark or details.address_landmark
        if found.is_emergency:
            details.urgency = "urgent"
            what = found.appliance_problem or text
            return {"handoff": {"code": "emergency", "priority": "urgent",
                                "reason": f"Possible safety risk reported: {what}."}}

        time = parse_time(text, bare_number_is_time=asked == "preferred_time_slot")
        if time.kind == "other_date":
            return {"handoff": {"code": "other_date", "priority": "normal",
                                "reason": "Customer wants a different date; this agent can only book tomorrow."}}
        if found.preferred_time_slot:
            details.preferred_time_slot = found.preferred_time_slot
            return {"time_options": [], "time_problem": ""}
        if time.kind in ("ambiguous", "closed"):
            details.preferred_time_slot = None
            return {"time_options": time.candidates, "time_problem": time.kind}
        return {}

    def ask_next(self, state: CallState) -> CallState:
        """Clarification: ask for one missing field."""
        missing: list[DetailField] = state["details"]["missing_fields"]
        # A vague time is settled at once. A rescheduling customer also cares about time first.
        time_first = "preferred_time_slot" in missing and (state["time_problem"] or state["call_intent"] == "reschedule")
        field: DetailField = "preferred_time_slot" if time_first else missing[0]
        language = state["language"]

        if field != "preferred_time_slot":
            question = say(f"ask_{field}", language)
        elif state["time_problem"]:
            question = say(f"ask_time_{state['time_problem']}", language, options=spoken_options(state["time_options"], language))
        elif state["call_intent"] == "confirm":
            question = say("ask_time_confirm", language, slot=spoken_slot(state["booked_slot"], language))
        else:
            question = say("ask_time_open", language, options=spoken_options(list(TIME_SLOTS), language))

        spoken = question
        if state["failed_clarifications"] and not state["time_problem"]:
            spoken = say("sorry_repeat", language, question=question)
        return {"asked_field": field, "pending_question": question, "messages": [agent_message(spoken)]}
