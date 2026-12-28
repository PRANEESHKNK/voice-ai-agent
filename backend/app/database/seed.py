"""Creates the tables and loads the mock data for tomorrow."""

import json
import logging
from typing import Any

from sqlalchemy import select

from app.config.settings import DATA_DIR, get_settings
from app.database.mongo import get_agent_log
from app.database.postgres import get_engine, new_session
from app.models.tables import (
    Appointment, Base, Customer, Technician, TechnicianAvailability,
    TechnicianSchedule, WaitingListEntry,
)

logger = logging.getLogger(__name__)


def read_data(name: str) -> list[dict[str, Any]]:
    return json.loads((DATA_DIR / f"{name}.json").read_text(encoding="utf-8"))


def seed() -> None:
    """Insert 14 customers, 3 technicians, 10 visits and 4 waiting-list entries."""
    tomorrow = get_settings().tomorrow()
    with new_session() as session, session.begin():
        session.add_all(Customer(**row) for row in read_data("customers"))
        technicians = read_data("technicians")
        session.add_all(Technician(id=t["id"], name=t["name"], zone=t["zone"]) for t in technicians)
        session.flush()
        session.add_all(
            TechnicianAvailability(technician_id=t["id"], visit_date=tomorrow, time_slot=slot)
            for t in technicians for slot in t["slots"]
        )
        visits = read_data("appointments")
        session.add_all(
            Appointment(id=v["id"], customer_id=v["customer_id"], appliance=v["appliance"],
                        visit_date=tomorrow, time_slot=v["time_slot"], status="pending")
            for v in visits
        )
        session.flush()
        # A booked visit reserves its technician before the customer confirms.
        session.add_all(
            TechnicianSchedule(technician_id=v["technician_id"], visit_date=tomorrow,
                               time_slot=v["time_slot"], appointment_id=v["id"], status="held",
                               reason="Booked earlier; waiting for the customer to confirm.")
            for v in visits
        )
        session.add_all(WaitingListEntry(**row) for row in read_data("waiting_list"))


def reset_demo() -> None:
    """Delete everything and start again with fresh data for tomorrow."""
    Base.metadata.drop_all(get_engine())
    Base.metadata.create_all(get_engine())
    seed()
    log = get_agent_log()
    if log.is_up():
        log.clear()
    logger.info("Demo data reset for %s", get_settings().tomorrow())


def prepare_databases() -> None:
    """Safe to run on every start: creates what is missing and never deletes."""
    Base.metadata.create_all(get_engine())
    with new_session() as session:
        if session.scalar(select(Customer.id).limit(1)) is None:
            seed()
        elif session.scalar(
            select(Appointment.id).where(Appointment.visit_date == get_settings().tomorrow()).limit(1)
        ) is None:
            logger.warning("No visits for tomorrow. Use 'Reset demo data' to load a new day.")
    get_agent_log().prepare()
