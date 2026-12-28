"""Booking rules. Plain Python and SQL, with no LLM.

A language model may help to understand a customer, but it never books a slot.
Each public function here is one database transaction.
"""

from collections import defaultdict
from dataclasses import dataclass
from datetime import date
from itertools import permutations
from typing import Any

from sqlalchemy import exists, func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.config.settings import TIME_SLOTS, get_settings
from app.database.postgres import new_session
from app.models.tables import (
    Appointment, Customer, DoNotCall, Technician, TechnicianAvailability, TechnicianSchedule, WaitingListEntry,
)


@dataclass
class FreeSlot:
    technician_id: str
    technician_name: str
    visit_date: date
    time_slot: str


@dataclass
class BookingResult:
    booked: bool
    technician_id: str | None = None
    technician_name: str | None = None
    released: FreeSlot | None = None
    alternatives: list[str] | None = None


@dataclass
class WaitingListFill:
    customer_id: str
    customer_name: str
    appointment_id: str
    slot: FreeSlot


def find_free_slots(session: Session, visit_date: date, time_slot: str | None = None) -> list[tuple[FreeSlot, str]]:
    """Every (technician, slot) that is available and not taken, with the technician's zone."""
    taken = exists().where(
        TechnicianSchedule.technician_id == TechnicianAvailability.technician_id,
        TechnicianSchedule.visit_date == TechnicianAvailability.visit_date,
        TechnicianSchedule.time_slot == TechnicianAvailability.time_slot,
    )
    query = (
        select(TechnicianAvailability, Technician)
        .join(Technician)
        .where(TechnicianAvailability.visit_date == visit_date, ~taken)
        .order_by(TechnicianAvailability.time_slot, Technician.id)
    )
    if time_slot:
        query = query.where(TechnicianAvailability.time_slot == time_slot)
    return [(FreeSlot(t.id, t.name, a.visit_date, a.time_slot), t.zone) for a, t in session.execute(query)]


def _rank(session: Session, options: list[tuple[FreeSlot, str]], customer_zone: str) -> list[FreeSlot]:
    """Best technician first: same zone, then the one with fewer jobs that day."""
    if not options:
        return []
    jobs = dict(session.execute(
        select(TechnicianSchedule.technician_id, func.count())
        .where(TechnicianSchedule.visit_date == options[0][0].visit_date)
        .group_by(TechnicianSchedule.technician_id)
    ).all())
    ranked = sorted(options, key=lambda o: (o[1] != customer_zone, jobs.get(o[0].technician_id, 0), o[0].technician_id))
    return [slot for slot, _ in ranked]


def book(appointment_id: str, time_slot: str, reason: str) -> BookingResult:
    """Confirm the visit in this slot, moving it if needed.

    The old slot is given up only when the new one is secured, in the same transaction.
    """
    with new_session() as session, session.begin():
        # Row lock: two calls cannot change the same visit at the same time.
        visit = session.get_one(Appointment, appointment_id, with_for_update=True)
        current = session.scalar(select(TechnicianSchedule).where(TechnicianSchedule.appointment_id == appointment_id))

        if current and current.time_slot == time_slot:
            current.status, current.reason = "confirmed", reason
            visit.status, visit.status_reason, visit.time_slot = "confirmed", reason, time_slot
            technician = session.get_one(Technician, current.technician_id)
            _mark_waiting_entry(session, visit, "booked")
            return BookingResult(True, technician.id, technician.name)

        released = _as_free_slot(session, current) if current else None
        for option in _rank(session, find_free_slots(session, visit.visit_date, time_slot), visit.customer.zone):
            try:
                # Savepoint: if another transaction took the slot first, the unique
                # constraint raises here and we try the next technician.
                with session.begin_nested():
                    if current is None:
                        current = TechnicianSchedule(appointment_id=visit.id, visit_date=visit.visit_date)
                        session.add(current)
                    current.technician_id, current.time_slot = option.technician_id, time_slot
                    current.status, current.reason = "confirmed", reason
                    session.flush()
            except IntegrityError:
                session.expire_all()
                current = session.scalar(
                    select(TechnicianSchedule).where(TechnicianSchedule.appointment_id == appointment_id))
                continue
            visit.status, visit.status_reason, visit.time_slot = "confirmed", reason, time_slot
            _mark_waiting_entry(session, visit, "booked")
            return BookingResult(True, option.technician_id, option.technician_name, released)

        # Full. The customer's own current slot is still a valid choice for them.
        open_slots = {slot.time_slot for slot, _ in find_free_slots(session, visit.visit_date)}
        if current:
            open_slots.add(current.time_slot)
        return BookingResult(False, alternatives=[s for s in TIME_SLOTS if s in open_slots])


def cancel(appointment_id: str, reason: str) -> FreeSlot | None:
    """Cancel the visit and give its slot back. Returns the slot that became free."""
    with new_session() as session, session.begin():
        visit = session.get_one(Appointment, appointment_id, with_for_update=True)
        visit.status, visit.status_reason, visit.next_call_after = "cancelled", reason, None
        _mark_waiting_entry(session, visit, "declined")
        row = session.scalar(select(TechnicianSchedule).where(TechnicianSchedule.appointment_id == appointment_id))
        if row is None:
            return None
        freed = _as_free_slot(session, row)
        session.delete(row)
        return freed


def fill_from_waiting_list(slot: FreeSlot) -> WaitingListFill | None:
    """Offer a free slot to the first person in the queue who can use it.

    The slot is only held. That customer still has to confirm on a call.
    """
    with new_session() as session, session.begin():
        opted_out = exists().where(DoNotCall.customer_id == WaitingListEntry.customer_id)
        entry = session.scalar(
            select(WaitingListEntry)
            .where(WaitingListEntry.status == "waiting", WaitingListEntry.acceptable_slots.contains([slot.time_slot]), ~opted_out)
            .order_by(WaitingListEntry.position)
            .limit(1)
            .with_for_update(skip_locked=True)  # two free slots never go to the same person
        )
        if entry is None:
            return None
        reason = f"Slot became free; {entry.customer.name} is first on the waiting list for {slot.time_slot}."
        visit = Appointment(id=f"A{100 + entry.position}", customer_id=entry.customer_id, appliance=entry.appliance,
                            visit_date=slot.visit_date, time_slot=slot.time_slot, status="pending",
                            status_reason=reason, source="waiting_list")
        try:
            with session.begin_nested():
                session.add(visit)
                session.flush()
                session.add(TechnicianSchedule(technician_id=slot.technician_id, visit_date=slot.visit_date,
                                               time_slot=slot.time_slot, appointment_id=visit.id, status="held", reason=reason))
                session.flush()
        except IntegrityError:
            return None  # someone booked the slot in the meantime
        entry.status = "offered"
        return WaitingListFill(entry.customer_id, entry.customer.name, visit.id, slot)


def optimise_technicians(visit_date: date) -> list[str]:
    """Swap technicians inside a slot so that more of them work in their own zone.

    A swap never changes a customer's time. A slot has at most three technicians, so
    trying every arrangement (at most 6) is fast and always finds the best one.
    """
    notes: list[str] = []
    with new_session() as session, session.begin():
        zones = dict(session.execute(select(Technician.id, Technician.zone)).all())
        names = dict(session.execute(select(Technician.id, Technician.name)).all())
        available: dict[str, list[str]] = defaultdict(list)
        for row in session.scalars(select(TechnicianAvailability).where(TechnicianAvailability.visit_date == visit_date)
                                   .order_by(TechnicianAvailability.technician_id)):
            available[row.time_slot].append(row.technician_id)
        for time_slot in TIME_SLOTS:
            rows = session.execute(
                select(TechnicianSchedule, Customer)
                .join(Appointment, Appointment.id == TechnicianSchedule.appointment_id)
                .join(Customer, Customer.id == Appointment.customer_id)
                .where(TechnicianSchedule.visit_date == visit_date, TechnicianSchedule.time_slot == time_slot)
                .order_by(TechnicianSchedule.id).with_for_update(of=TechnicianSchedule)
            ).all()
            if not rows:
                continue

            def score(plan: tuple[str, ...]) -> tuple[int, int]:
                same_zone = sum(zones[t] == customer.zone for t, (_, customer) in zip(plan, rows))
                unchanged = sum(t == row.technician_id for t, (row, _) in zip(plan, rows))
                return same_zone, unchanged  # on a tie, change as little as possible

            best = max(permutations(available[time_slot], len(rows)), key=score)
            moves = [(row, customer, t) for t, (row, customer) in zip(best, rows) if t != row.technician_id]
            if not moves:
                continue
            # The unique constraint would refuse a direct swap, so remove and insert again.
            fresh = [dict(technician_id=t, visit_date=visit_date, time_slot=time_slot, appointment_id=row.appointment_id,
                          status=row.status, reason=row.reason) for row, _, t in moves]
            for row, _, _ in moves:
                session.delete(row)
            session.flush()
            session.add_all(TechnicianSchedule(**values) for values in fresh)
            session.flush()
            notes += [f"{customer.name} ({time_slot}) moved to {names[t]}"
                      + (" to match their zone." if zones[t] == customer.zone else " to make room for a zone match.")
                      for _, customer, t in moves]
    return notes


def read_schedule(visit_date: date | None = None) -> dict[str, Any]:
    """Tomorrow's schedule for each technician, including the free slots."""
    visit_date = visit_date or get_settings().tomorrow()
    with new_session() as session:
        booked = {
            (row.technician_id, row.time_slot): (row, visit, customer)
            for row, visit, customer in session.execute(
                select(TechnicianSchedule, Appointment, Customer)
                .join(Appointment, Appointment.id == TechnicianSchedule.appointment_id)
                .join(Customer, Customer.id == Appointment.customer_id)
                .where(TechnicianSchedule.visit_date == visit_date))
        }
        working = {(a.technician_id, a.time_slot) for a in session.scalars(
            select(TechnicianAvailability).where(TechnicianAvailability.visit_date == visit_date))}
        technicians = session.scalars(select(Technician).order_by(Technician.id)).all()

    def cell(technician_id: str, slot: str) -> dict[str, Any]:
        if (technician_id, slot) not in working:
            return {"time_slot": slot, "state": "off"}
        if (technician_id, slot) not in booked:
            return {"time_slot": slot, "state": "free"}
        row, visit, customer = booked[technician_id, slot]
        return {
            "time_slot": slot, "state": "review" if visit.status == "human_review" else row.status,
            "appointment_id": visit.id, "customer_id": customer.id, "customer_name": customer.name, "zone": customer.zone,
            "appliance": visit.appliance, "problem": visit.appliance_problem, "landmark": visit.address_landmark,
            "from_waiting_list": visit.source == "waiting_list", "reason": row.reason,
        }

    return {
        "visit_date": visit_date.isoformat(), "time_slots": list(TIME_SLOTS),
        "technicians": [{"id": t.id, "name": t.name, "zone": t.zone,
                         "slots": [cell(t.id, slot) for slot in TIME_SLOTS]} for t in technicians],
    }


def _as_free_slot(session: Session, row: TechnicianSchedule) -> FreeSlot:
    technician = session.get_one(Technician, row.technician_id)
    return FreeSlot(technician.id, technician.name, row.visit_date, row.time_slot)


def _mark_waiting_entry(session: Session, visit: Appointment, status: str) -> None:
    if visit.source == "waiting_list":
        entry = session.scalar(select(WaitingListEntry).where(WaitingListEntry.customer_id == visit.customer_id))
        if entry:
            entry.status = status
