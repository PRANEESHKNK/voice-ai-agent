"""The LangGraph workflow that connects the three agents.

One graph run = one phone call. The `listen` node pauses the run with `interrupt()`
until the customer replies, and the PostgreSQL checkpointer stores the paused state.
So a call survives a server restart, and every step can be inspected later.
"""

import logging
from datetime import UTC, datetime, timedelta
from typing import Any

from langgraph.checkpoint.base import BaseCheckpointSaver
from langgraph.graph import END, START, StateGraph
from langgraph.graph.state import CompiledStateGraph
from langgraph.types import interrupt
from sqlalchemy import update

from app.agents.calling_agent import CallingAgent, is_settled
from app.agents.decision_agent import DecisionAgent
from app.agents.detail_agent import DetailAgent
from app.config.settings import get_settings
from app.database.mongo import AgentLog
from app.database.postgres import new_session
from app.graph.state import CallState, agent_message, last_question
from app.models.tables import Appointment
from app.rag.knowledge_base import KnowledgeBase
from app.services import scheduling
from app.services.llm import LanguageModel
from app.services.messages import say

logger = logging.getLogger(__name__)


def step(node: str, note: str) -> list[dict[str, Any]]:
    """One entry of the execution path that the dashboard shows."""
    return [{"node": node, "note": note, "at": datetime.now(UTC).isoformat()}]


def build_graph(model: LanguageModel, knowledge: KnowledgeBase, log: AgentLog,
                checkpointer: BaseCheckpointSaver | None = None) -> CompiledStateGraph:
    calling, detail, decision = CallingAgent(model), DetailAgent(model, log), DecisionAgent(log)

    # --- Nodes --------------------------------------------------------------

    def calling_agent(state: CallState) -> CallState:
        if "stage" not in state:
            result = calling.open_call(state)
            note = "Call blocked: customer opted out" if result.get("outcome") else f"Call started (attempt {result['attempt']})"
        else:
            result = calling.handle_reply(state)
            note = f"Understood the reply as: {result['intent']}"
        return {**result, "path": step("calling_agent", note)}

    def listen(state: CallState) -> CallState:
        # The run stops here. `interrupt` returns only when the customer's reply arrives.
        reply = interrupt({"agent_says": last_question(state)})
        said = {"role": "customer", "type": reply["type"], "text": reply["value"] or "(no response)"}
        return {"customer_input": reply, "turn": state["turn"] + 1, "messages": [said],
                "path": step("listen", f"Customer: {said['text'][:80]}")}

    def save_no_answer(state: CallState) -> CallState:
        """Follow-up policy: call again after 30 minutes, and give up after 3 attempts."""
        settings = get_settings()
        if is_settled(state["appointment_id"]):
            return {"outcome": "no_change", "next_step": "end",
                    "path": step("save_no_answer", "No answer, but an earlier call already confirmed this visit")}
        attempt, limit = state["attempt"], settings.max_call_attempts
        last = attempt >= limit
        reason = f"No answer on attempt {attempt} of {limit}; " + (
            "staff should follow up." if last else f"call again in {settings.retry_after_minutes} minutes.")
        retry_at = None if last else datetime.now(UTC) + timedelta(minutes=settings.retry_after_minutes)
        with new_session() as session, session.begin():
            session.execute(update(Appointment).where(Appointment.id == state["appointment_id"])
                            .values(status="no_answer", status_reason=reason, next_call_after=retry_at))
        result: CallState = {"outcome": "no_answer", "next_step": "end", "path": step("save_no_answer", reason)}
        if last:
            result |= {"next_step": "human_handoff",
                       "handoff": {"code": "no_answer_limit", "priority": "normal", "reason": reason}}
        else:
            result["decisions"] = [decision._decide(state["customer_id"], "call_again", reason, call_id=state["call_id"])]
        return result

    def release_slot(state: CallState) -> CallState:
        freed = scheduling.cancel(state["appointment_id"], "Customer cancelled the visit on the call.")
        return {"freed_slot": {**vars(freed)} if freed else None, "outcome": "cancelled",
                "next_step": "decision_agent" if freed else "schedule_generation",
                "messages": [agent_message(say("cancelled", state["language"]))],
                "path": step("release_slot", f"Released {freed.technician_name}, {freed.time_slot}" if freed else "No slot was held")}

    def record_opt_out(state: CallState) -> CallState:
        return {**calling.record_opt_out(state), "path": step("record_opt_out", "Saved in do_not_call")}

    def answer_question(state: CallState) -> CallState:
        question = state["customer_input"]["value"]
        answer = knowledge.answer(question)
        record = {"question": question, "answered": answer.answered, "sources": answer.sources, "retrieved": answer.retrieved}
        if not answer.answered:
            code = "unknown_price" if answer.is_price_question else "unknown_answer"
            return {"retrievals": [record], "next_step": "human_handoff",
                    "handoff": {"code": code, "priority": "normal",
                                "reason": f"The knowledge base has no confirmed answer to: \"{question}\""},
                    "path": step("answer_question", "No confirmed answer in the knowledge base")}
        # Answer, then repeat the question that the customer still has to answer.
        text = f"{answer.text}\n{state['pending_question']}"
        return {"retrievals": [record], "next_step": "listen", "messages": [{**agent_message(text), "sources": answer.sources}],
                "path": step("answer_question", f"Answered from {', '.join(answer.sources)}")}

    def detail_agent(state: CallState) -> CallState:
        result = detail.collect(state)
        missing = result["details"]["missing_fields"]
        note = ("Needs a human: " + result["handoff"]["reason"] if result["handoff"]
                else "Still missing: " + ", ".join(missing) if missing else "All details collected")
        return {**result, "path": step("detail_agent", note)}

    def clarification(state: CallState) -> CallState:
        result = detail.ask_next(state)
        return {**result, "path": step("clarification", f"Asked for {result['asked_field']}")}

    def decision_agent(state: CallState) -> CallState:
        result = decision.decide_all() if state.get("mode") == "schedule" else decision.decide_call(state)
        reasons = [d["reason"] for d in result.get("decisions", [])]
        note = f"{len(reasons)} decisions" if len(reasons) > 2 else " ".join(reasons) or result["handoff"]["reason"]
        return {**result, "path": step("decision_agent", note)}

    def offer_alternative(state: CallState) -> CallState:
        return {**decision.offer_alternative(state), "path": step("offer_alternative", "Offered: " + ", ".join(state["time_options"]))}

    def human_handoff(state: CallState) -> CallState:
        return {**decision.hand_off(state), "path": step("human_handoff", state["handoff"]["reason"])}

    def schedule_generation(state: CallState) -> CallState:
        schedule = scheduling.read_schedule()
        cells = [slot for t in schedule["technicians"] for slot in t["slots"]]
        count = {s: sum(c["state"] == s for c in cells) for s in ("confirmed", "held", "review", "free")}
        note = ", ".join(f"{n} {name}" for name, n in count.items())
        return {"schedule": schedule, "path": step("schedule_generation", note)}

    # --- Edges --------------------------------------------------------------

    def next_step(state: CallState) -> str:
        """Agents decide where to go; the graph limits them to the edges listed below."""
        return state["next_step"]

    def entry(state: CallState) -> str:
        return "decision_agent" if state.get("mode") == "schedule" else "calling_agent"

    def route(*targets: str) -> dict[str, str]:
        return {t: END if t == "end" else t for t in targets}

    graph = StateGraph(CallState)
    for node in (calling_agent, listen, save_no_answer, release_slot, record_opt_out, answer_question, detail_agent,
                 clarification, decision_agent, offer_alternative, human_handoff, schedule_generation):
        graph.add_node(node.__name__, node)

    graph.add_conditional_edges(START, entry, route("calling_agent", "decision_agent"))
    graph.add_conditional_edges("calling_agent", next_step, route(
        "listen", "save_no_answer", "release_slot", "record_opt_out", "answer_question", "detail_agent", "human_handoff", "end"))
    graph.add_edge("listen", "calling_agent")
    graph.add_conditional_edges("save_no_answer", next_step, route("human_handoff", "end"))
    graph.add_conditional_edges("release_slot", next_step, route("decision_agent", "schedule_generation"))
    graph.add_conditional_edges("record_opt_out", next_step, route("human_handoff", "end"))
    graph.add_conditional_edges("answer_question", next_step, route("listen", "human_handoff"))
    graph.add_conditional_edges("detail_agent", next_step, route("clarification", "human_handoff", "decision_agent"))
    graph.add_edge("clarification", "listen")
    graph.add_conditional_edges("decision_agent", next_step, route("offer_alternative", "human_handoff", "schedule_generation"))
    graph.add_edge("offer_alternative", "listen")
    graph.add_edge("human_handoff", END)
    graph.add_edge("schedule_generation", END)
    return graph.compile(checkpointer=checkpointer, name="voice_ai_agent")
