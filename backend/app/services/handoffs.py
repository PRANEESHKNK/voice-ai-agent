"""The staff queue: list the cases that agents passed on, and let a person close them."""

from datetime import UTC, datetime
from typing import Any, Literal

from bson import ObjectId
from bson.errors import InvalidId

from app.database.mongo import get_agent_log
from app.services import scheduling

Action = Literal["book", "cancel"]


class HandoffNotFound(Exception):
    pass


class HandoffConflict(Exception):
    pass


def list_handoffs() -> list[dict[str, Any]]:
    """Open cases first, urgent before normal, newest first."""
    rows = list(get_agent_log().db.human_escalations.find().sort("created_at", -1))
    rows.sort(key=lambda r: (r["status"] != "open", r["priority"] != "urgent"))
    return [{"id": str(row["_id"]), **{k: v for k, v in row.items() if k != "_id"}} for row in rows]


def resolve(handoff_id: str, action: Action, time_slot: str | None, note: str) -> dict[str, Any]:
    """A staff member decides. Only here can an urgent case be booked."""
    collection, log = get_agent_log().db.human_escalations, get_agent_log()
    try:
        case = collection.find_one({"_id": ObjectId(handoff_id)})
    except InvalidId as problem:
        raise HandoffNotFound("This case does not exist.") from problem
    if case is None:
        raise HandoffNotFound("This case does not exist.")
    if case["status"] != "open" or not case.get("appointment_id"):
        raise HandoffConflict("This case is already closed or has no visit.")

    detail = f" Note: {note}" if note else ""
    if action == "book":
        slot = time_slot or case["held_slot"]
        reason = f"Approved by staff after review.{detail}"
        result = scheduling.book(case["appointment_id"], slot, reason)
        if not result.booked:
            raise HandoffConflict(f"{slot} is full. Open slots: {', '.join(result.alternatives or []) or 'none'}.")
        decision = {"decision": "assigned", "technician_id": result.technician_id, "time_slot": slot}
        freed = result.released
    else:
        reason = f"Cancelled by staff after review.{detail}"
        freed = scheduling.cancel(case["appointment_id"], reason)
        decision = {"decision": "cancelled"}
    log.insert("agent_decisions", {"customer_id": case["customer_id"], "agent": "human", "reason": reason, **decision})
    if freed and (fill := scheduling.fill_from_waiting_list(freed)):
        log.insert("agent_decisions", {
            "customer_id": fill.customer_id, "agent": "decision_agent", "decision": "waiting_list_assigned",
            "technician_id": freed.technician_id, "time_slot": freed.time_slot,
            "reason": f"{fill.customer_name} is first in the queue for {freed.time_slot}; held until they confirm."})
    collection.update_one({"_id": case["_id"]}, {"$set": {
        "status": "resolved", "resolution": action, "resolution_note": note, "resolved_at": datetime.now(UTC)}})
    return {"id": handoff_id, "status": "resolved", "reason": reason, **decision}
