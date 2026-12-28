"""Runs calls through the graph and keeps a readable record of each one."""

import atexit
import logging
import threading
import time
import uuid
from collections import defaultdict
from functools import lru_cache
from typing import Any

from langgraph.checkpoint.postgres import PostgresSaver
from langgraph.graph.state import CompiledStateGraph
from langgraph.types import Command
from psycopg.rows import dict_row
from psycopg_pool import ConnectionPool
from sqlalchemy import update

from app.agents.calling_agent import CallNotAllowed, CustomerNotFound
from app.config.settings import get_settings
from app.database.mongo import AgentLog, get_agent_log
from app.database.postgres import new_session
from app.graph.state import CustomerInput
from app.graph.workflow import build_graph
from app.models.tables import Appointment
from app.rag.knowledge_base import get_knowledge_base
from app.services.llm import LanguageModel, get_language_model

logger = logging.getLogger(__name__)


class CallNotFound(Exception):
    pass


class CallClosed(Exception):
    pass


class CallFailed(Exception):
    pass


class CallService:
    def __init__(self, graph: CompiledStateGraph, model: LanguageModel, log: AgentLog) -> None:
        self.graph, self.model, self.log = graph, model, log
        self._locks: dict[str, threading.Lock] = defaultdict(threading.Lock)

    # --- Public API ---------------------------------------------------------

    def start(self, customer_id: str) -> dict[str, Any]:
        call_id = str(uuid.uuid4())
        self._run(call_id, customer_id, {"mode": "call", "call_id": call_id, "customer_id": customer_id})
        return self.view(call_id)

    def reply(self, call_id: str, customer_input: CustomerInput) -> dict[str, Any]:
        # One reply at a time, so that a double click cannot run the same step twice.
        with self._locks[call_id]:
            snapshot = self.graph.get_state(self._config(call_id))
            if not snapshot.values:
                raise CallNotFound("This call does not exist.")
            if not snapshot.next:
                raise CallClosed("This call has already ended.")
            state = snapshot.values
            with new_session() as session:
                visit = session.get(Appointment, state["appointment_id"])
                if visit is None or visit.active_call_id != call_id:
                    raise CallClosed("A newer call for this customer has replaced this one.")
            self._run(call_id, state["customer_id"], Command(resume=dict(customer_input)))
        return self.view(call_id)

    def view(self, call_id: str) -> dict[str, Any]:
        snapshot = self.graph.get_state(self._config(call_id))
        if not snapshot.values:
            raise CallNotFound("This call does not exist.")
        s = snapshot.values
        return {
            "call_id": call_id, "customer_id": s["customer_id"], "appointment_id": s.get("appointment_id"),
            "attempt": s.get("attempt"), "status": "waiting_for_customer" if snapshot.next else "ended",
            "stage": s.get("stage"), "language": s.get("language"), "outcome": s.get("outcome") or None,
            "messages": s.get("messages", []), "details": s.get("details") or None, "handoff": s.get("handoff"),
            "decisions": s.get("decisions", []), "path": s.get("path", []), "retrievals": s.get("retrievals", []),
            "engine": self.model.name,
        }

    def build_schedule(self) -> dict[str, Any]:
        """Run the Decision Agent over the whole day, through the same graph."""
        run_id = f"schedule-{uuid.uuid4()}"
        result = self._run(run_id, None, {"mode": "schedule", "call_id": run_id})
        return {"schedule": result["schedule"], "decisions": result["decisions"]}

    # --- Internals ----------------------------------------------------------

    @staticmethod
    def _config(call_id: str) -> dict[str, Any]:
        return {"configurable": {"thread_id": call_id}}

    def _run(self, call_id: str, customer_id: str | None, graph_input: Any) -> dict[str, Any]:
        """Run the graph until it waits for the customer or ends."""
        config = self._config(call_id) | {
            "run_name": "voice_ai_agent", "tags": [self.model.name],
            # thread_id groups all turns of one call into one LangSmith thread.
            "metadata": {"thread_id": call_id, "customer_id": customer_id}, "recursion_limit": 25,
        }
        started, error = time.perf_counter(), None
        try:
            return self.graph.invoke(graph_input, config)
        except (CustomerNotFound, CallNotAllowed) as problem:
            error = f"{type(problem).__name__}: {problem}"
            raise
        except Exception as problem:
            error = f"{type(problem).__name__}: {problem}"
            logger.exception("Call %s failed", call_id)
            if customer_id:
                self._fail_safe(call_id, customer_id)
            raise CallFailed("The call could not continue. The case was passed to our staff.") from problem
        finally:
            self._record_run(call_id, customer_id, error, round((time.perf_counter() - started) * 1000))

    def _fail_safe(self, call_id: str, customer_id: str) -> None:
        """After a crash, a person takes over. The visit is never left half-confirmed."""
        reason = "A technical error stopped the call."
        try:
            with new_session() as session, session.begin():
                session.execute(update(Appointment).where(Appointment.active_call_id == call_id)
                                .values(status="human_review", status_reason=reason, active_call_id=None))
        except Exception:
            logger.exception("Could not mark the visit for review")
        self.log.insert("human_escalations", {"call_id": call_id, "customer_id": customer_id, "customer_name": customer_id,
                                              "code": "system_error", "reason": reason, "priority": "normal", "status": "open"})

    def _record_run(self, call_id: str, customer_id: str | None, error: str | None, duration_ms: int) -> None:
        values = self.graph.get_state(self._config(call_id)).values if not error else {}
        self.log.insert("execution_runs", {
            "call_id": call_id, "customer_id": customer_id, "status": "error" if error else "ok", "error": error,
            "duration_ms": duration_ms, "engine": self.model.last_engine, "turn": values.get("turn"),
            "outcome": values.get("outcome") or None, "nodes": [p["node"] for p in values.get("path", [])]})
        if values and customer_id:
            self.log.save_for_call("call_transcripts", call_id, {
                "customer_id": customer_id, "appointment_id": values.get("appointment_id"), "attempt": values.get("attempt"),
                "language": values.get("language"), "outcome": values.get("outcome") or "in_progress",
                "messages": values.get("messages", []), "retrievals": values.get("retrievals", []),
                "path": [p["node"] for p in values.get("path", [])]})


@lru_cache
def get_call_service() -> CallService:
    dsn = get_settings().database_url.replace("postgresql+psycopg", "postgresql")
    pool = ConnectionPool(dsn, min_size=1, max_size=8, open=True,
                          kwargs={"autocommit": True, "prepare_threshold": 0, "row_factory": dict_row})
    atexit.register(pool.close)
    checkpointer = PostgresSaver(pool)
    checkpointer.setup()
    model, log = get_language_model(), get_agent_log()
    return CallService(build_graph(model, get_knowledge_base(), log, checkpointer), model, log)
