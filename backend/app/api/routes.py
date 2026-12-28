"""REST API used by the dashboard. Interactive docs: http://localhost:8000/docs"""

from collections import Counter
from typing import Any

from fastapi import APIRouter
from sqlalchemy import func, select, text

from app.config.settings import get_settings
from app.database.mongo import get_agent_log
from app.database.postgres import get_engine, new_session
from app.database.seed import reset_demo
from app.models.tables import Appointment, CallResponse, Customer, DoNotCall, TechnicianSchedule, WaitingListEntry
from app.rag.knowledge_base import get_knowledge_base
from app.schemas.api import CustomerReply, Question, ResolveHandoff, StartCall
from app.services import handoffs, scheduling
from app.services.calls import get_call_service

router = APIRouter(prefix="/api")

# "Pending" on the dashboard = every visit that still needs a finished call.
UNFINISHED = ("pending", "no_answer", "reschedule_requested", "needs_clarification")


@router.get("/health")
def health() -> dict[str, Any]:
    settings = get_settings()
    try:
        with get_engine().connect() as connection:
            connection.execute(text("SELECT 1"))
        postgres = True
    except Exception:
        postgres = False
    service = get_call_service()
    return {
        "postgres": postgres, "mongo": get_agent_log().is_up(), "language_engine": service.model.name,
        "last_engine_used": service.model.last_engine, "embeddings": get_knowledge_base().embedding_name,
        "langsmith": settings.tracing_ready, "visit_date": settings.tomorrow().isoformat(),
    }


@router.get("/dashboard")
def dashboard() -> dict[str, Any]:
    tomorrow = get_settings().tomorrow()
    with new_session() as session:
        visits = Counter(dict(session.execute(
            select(Appointment.status, func.count()).where(Appointment.visit_date == tomorrow).group_by(Appointment.status)).all()))
        # A visit counts as confirmed only when a technician is booked for it.
        booked = session.scalar(select(func.count()).select_from(TechnicianSchedule).where(
            TechnicianSchedule.visit_date == tomorrow, TechnicianSchedule.status == "confirmed"))
        waiting = session.scalar(select(func.count()).select_from(WaitingListEntry).where(WaitingListEntry.status == "waiting"))
        opted_out = session.scalar(select(func.count()).select_from(DoNotCall))
        recent = session.execute(
            select(CallResponse, Customer.name).join(Customer, Customer.id == CallResponse.customer_id)
            .order_by(CallResponse.id.desc()).limit(8)).all()
    log = get_agent_log()
    decisions = list(log.db.agent_decisions.find({}, {"_id": 0}).sort("created_at", -1).limit(8)) if log.is_up() else []
    return {
        "total": sum(visits.values()), "confirmed": booked, "cancelled": visits["cancelled"],
        "pending": sum(visits[s] for s in UNFINISHED) + visits["confirmed"] - booked,
        "human_review": visits["human_review"], "waiting_list": waiting, "opted_out": opted_out,
        "recent_responses": [{"customer": name, "type": r.response_type, "raw": r.raw_input,
                              "interpreted_as": r.interpreted_as, "at": r.created_at} for r, name in recent],
        "recent_decisions": decisions,
    }


@router.get("/customers")
def customers() -> list[dict[str, Any]]:
    tomorrow = get_settings().tomorrow()
    with new_session() as session:
        rows = session.execute(
            select(Appointment, Customer, DoNotCall.customer_id, TechnicianSchedule.status)
            .join(Customer, Customer.id == Appointment.customer_id)
            .outerjoin(DoNotCall, DoNotCall.customer_id == Customer.id)
            .outerjoin(TechnicianSchedule, TechnicianSchedule.appointment_id == Appointment.id)
            .where(Appointment.visit_date == tomorrow).order_by(Appointment.id)).all()
    return [{"id": c.id, "name": c.name, "phone": c.phone, "zone": c.zone, "language": c.language, "appointment_id": a.id,
             "appliance": a.appliance, "time_slot": a.time_slot, "status": a.status, "status_reason": a.status_reason,
             "booked": booking == "confirmed", "source": a.source, "call_attempts": a.call_attempts,
             "next_call_after": a.next_call_after, "opted_out": opted is not None} for a, c, opted, booking in rows]


@router.get("/waiting-list")
def waiting_list() -> list[dict[str, Any]]:
    with new_session() as session:
        entries = session.scalars(select(WaitingListEntry).order_by(WaitingListEntry.position)).all()
        return [{"position": e.position, "customer_id": e.customer_id, "name": e.customer.name, "appliance": e.appliance,
                 "acceptable_slots": e.acceptable_slots, "status": e.status} for e in entries]


# --- Calls ------------------------------------------------------------------

@router.post("/calls", status_code=201)
def start_call(body: StartCall) -> dict[str, Any]:
    return get_call_service().start(body.customer_id)


@router.post("/calls/{call_id}/reply")
def reply(call_id: str, body: CustomerReply) -> dict[str, Any]:
    return get_call_service().reply(call_id, {"type": body.type, "value": body.value})


@router.get("/calls/{call_id}")
def get_call(call_id: str) -> dict[str, Any]:
    return get_call_service().view(call_id)


@router.get("/calls")
def list_calls() -> list[dict[str, Any]]:
    rows = get_agent_log().db.call_transcripts.find({}, {"_id": 0}).sort("created_at", -1).limit(30)
    return [{"call_id": r["call_id"], "customer_id": r["customer_id"], "outcome": r["outcome"], "attempt": r.get("attempt"),
             "turns": sum(m["role"] == "customer" for m in r["messages"]), "path": r["path"], "at": r["created_at"]} for r in rows]


@router.get("/workflow")
def workflow() -> dict[str, Any]:
    """The nodes and edges of the compiled graph, so the diagram always matches the code."""
    drawing = get_call_service().graph.get_graph()
    return {"nodes": list(drawing.nodes), "mermaid": drawing.draw_mermaid(),
            "edges": [{"from": e.source, "to": e.target, "conditional": e.conditional} for e in drawing.edges]}


# --- Schedule ---------------------------------------------------------------

@router.get("/schedule")
def schedule() -> dict[str, Any]:
    return scheduling.read_schedule()


@router.post("/schedule/generate")
def generate_schedule() -> dict[str, Any]:
    return get_call_service().build_schedule()


# --- Human handoff ----------------------------------------------------------

@router.get("/handoffs")
def list_handoffs() -> list[dict[str, Any]]:
    return handoffs.list_handoffs()


@router.post("/handoffs/{handoff_id}/resolve")
def resolve_handoff(handoff_id: str, body: ResolveHandoff) -> dict[str, Any]:
    return handoffs.resolve(handoff_id, body.action, body.time_slot, body.note)


# --- Knowledge base ---------------------------------------------------------

@router.get("/knowledge")
def knowledge() -> dict[str, Any]:
    base = get_knowledge_base()
    hidden = {"file", "also_asked"}
    entries = [{k: v for k, v in d.metadata.items() if k not in hidden} for d in base.documents]
    return {"embeddings": base.embedding_name, "faq": [e for e in entries if e["kind"] == "faq"],
            "prices": [e for e in entries if e["kind"] == "price"]}


@router.post("/knowledge/ask")
def ask(body: Question) -> dict[str, Any]:
    answer = get_knowledge_base().answer(body.question)
    return {"answered": answer.answered, "answer": answer.text, "is_price_question": answer.is_price_question,
            "sources": answer.sources, "retrieved": answer.retrieved}


@router.post("/demo/reset")
def reset() -> dict[str, str]:
    reset_demo()
    return {"status": "ok"}
