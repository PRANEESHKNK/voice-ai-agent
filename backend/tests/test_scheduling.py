"""Booking rules, including races and direct attempts to break the database rules."""

from concurrent.futures import ThreadPoolExecutor

import pytest
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError

from app.config.settings import get_settings
from app.database.postgres import new_session
from app.models.tables import DoNotCall, TechnicianSchedule, WaitingListEntry
from app.services import scheduling
from tests.scenarios import booking, visit


def schedule_row(**changes) -> TechnicianSchedule:
    values = dict(technician_id="T001", visit_date=get_settings().tomorrow(), time_slot="10:00-12:00", appointment_id="A005", status="held")
    return TechnicianSchedule(**{**values, **changes})


def test_database_refuses_a_double_booking():
    scheduling.cancel("A005", "test")  # A005 now has no booking, so only the slot rule can fail
    with new_session() as session, pytest.raises(IntegrityError, match="uq_technician_slot"):
        session.add(schedule_row())
        session.commit()


def test_database_refuses_a_slot_outside_availability():
    scheduling.cancel("A005", "test")
    with new_session() as session, pytest.raises(IntegrityError, match="fk_schedule_within_availability"):
        session.add(schedule_row(technician_id="T003", time_slot="12:00-14:00"))
        session.commit()


def test_two_customers_race_for_the_last_slot():
    # Only T002 is free at 16:00-18:00. Six customers ask at the same moment.
    ids = ["A001", "A002", "A003", "A004", "A005", "A006"]
    with ThreadPoolExecutor(len(ids)) as pool:
        results = list(pool.map(lambda i: scheduling.book(i, "16:00-18:00", "race"), ids))
    assert sum(r.booked for r in results) == 1
    with new_session() as session:
        per_slot = session.execute(select(func.count()).select_from(TechnicianSchedule)
                                   .group_by(TechnicianSchedule.technician_id, TechnicianSchedule.time_slot)).scalars().all()
    assert max(per_slot) == 1 and sum(per_slot) == 10  # nobody lost their old slot


def test_full_slot_offers_only_open_slots_and_keeps_the_old_one():
    result = scheduling.book("A005", "10:00-12:00", "test")
    assert not result.booked and result.alternatives == ["12:00-14:00", "16:00-18:00"]
    assert booking("C005").time_slot == "12:00-14:00"


def test_waiting_list_follows_order_and_preference():
    freed = scheduling.cancel("A001", "test")  # 10:00-12:00
    assert scheduling.fill_from_waiting_list(freed).customer_id == "W001"
    freed = scheduling.cancel("A002", "test")  # 10:00-12:00 again: W002 is next but cannot take it
    assert scheduling.fill_from_waiting_list(freed).customer_id == "W003"
    assert booking("W003").status == "held" and visit("W003").status == "pending"


def test_waiting_list_skips_customers_who_opted_out():
    with new_session() as session, session.begin():
        session.add(DoNotCall(customer_id="W001", call_id="x", customer_words="stop"))
    assert scheduling.fill_from_waiting_list(scheduling.cancel("A001", "test")).customer_id == "W003"


def test_one_waiting_customer_never_gets_two_slots():
    freed = [scheduling.cancel(i, "test") for i in ("A001", "A002", "A003")]
    with ThreadPoolExecutor(3) as pool:
        fills = [f for f in pool.map(scheduling.fill_from_waiting_list, freed) if f]
    assert len({f.customer_id for f in fills}) == len(fills)
    with new_session() as session:
        assert session.scalar(select(func.count()).select_from(WaitingListEntry).where(WaitingListEntry.status == "offered")) == len(fills)


def test_optimiser_matches_zones_without_changing_times():
    zones = {"T001": "North", "T002": "South", "T003": "East"}
    # Put the wrong technicians on the 10:00 jobs: C001 is North, C002 is South.
    with new_session() as session, session.begin():
        rows = {r.appointment_id: r for r in session.scalars(select(TechnicianSchedule).where(TechnicianSchedule.appointment_id.in_(["A001", "A002"])))}
        for row in rows.values():
            session.delete(row)
        session.flush()
        session.add_all([schedule_row(technician_id="T002", appointment_id="A001"), schedule_row(technician_id="T001", appointment_id="A002")])
    assert len(scheduling.optimise_technicians(get_settings().tomorrow())) >= 2
    assert zones[booking("C001").technician_id] == "North" and zones[booking("C002").technician_id] == "South"
    assert booking("C001").time_slot == booking("C002").time_slot == "10:00-12:00"
