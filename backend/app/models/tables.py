"""PostgreSQL tables.

The rule that matters most is enforced here, by the database itself:
one technician can hold only one job per slot (see TechnicianSchedule).
"""

from datetime import date, datetime

from sqlalchemy import (
    CheckConstraint, Date, DateTime, ForeignKey, ForeignKeyConstraint,
    Index, Integer, String, Text, UniqueConstraint, func, text,
)
from sqlalchemy.dialects.postgresql import ARRAY
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship

from app.config.settings import TIME_SLOTS

APPOINTMENT_STATUSES = (
    "pending",               # booked, not confirmed yet
    "confirmed",             # customer said yes
    "reschedule_requested",  # customer wants a different slot
    "needs_clarification",   # customer took back an earlier answer
    "no_answer",             # nobody picked up
    "cancelled",             # slot released
    "human_review",          # a person has to decide
)


def one_of(column: str, values: tuple[str, ...], name: str) -> CheckConstraint:
    allowed = ", ".join(f"'{value}'" for value in values)
    return CheckConstraint(f"{column} IN ({allowed})", name=name)


class Base(DeclarativeBase):
    pass


class Timestamps:
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )


class Customer(Timestamps, Base):
    __tablename__ = "customers"

    id: Mapped[str] = mapped_column(String(10), primary_key=True)
    name: Mapped[str] = mapped_column(String(100))
    phone: Mapped[str] = mapped_column(String(20), unique=True)
    zone: Mapped[str] = mapped_column(String(20))
    language: Mapped[str] = mapped_column(String(20), default="English")


class Technician(Timestamps, Base):
    __tablename__ = "technicians"

    id: Mapped[str] = mapped_column(String(10), primary_key=True)
    name: Mapped[str] = mapped_column(String(100))
    zone: Mapped[str] = mapped_column(String(20))


class TechnicianAvailability(Base):
    """One row for every slot in which a technician works."""

    __tablename__ = "technician_availability"
    __table_args__ = (one_of("time_slot", TIME_SLOTS, "ck_availability_slot"),)

    technician_id: Mapped[str] = mapped_column(ForeignKey("technicians.id"), primary_key=True)
    visit_date: Mapped[date] = mapped_column(Date, primary_key=True)
    time_slot: Mapped[str] = mapped_column(String(11), primary_key=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class Appointment(Timestamps, Base):
    __tablename__ = "appointments"
    __table_args__ = (
        one_of("status", APPOINTMENT_STATUSES, "ck_appointment_status"),
        one_of("time_slot", TIME_SLOTS, "ck_appointment_slot"),
        one_of("source", ("booking", "waiting_list"), "ck_appointment_source"),
        # A customer can have only one live visit per day.
        Index(
            "uq_one_live_visit_per_day", "customer_id", "visit_date",
            unique=True, postgresql_where=text("status <> 'cancelled'"),
        ),
        Index("ix_appointments_date_status", "visit_date", "status"),
    )

    id: Mapped[str] = mapped_column(String(10), primary_key=True)
    customer_id: Mapped[str] = mapped_column(ForeignKey("customers.id"))
    appliance: Mapped[str] = mapped_column(String(50))
    visit_date: Mapped[date] = mapped_column(Date)
    time_slot: Mapped[str] = mapped_column(String(11))
    status: Mapped[str] = mapped_column(String(30), default="pending")
    status_reason: Mapped[str | None] = mapped_column(Text)
    source: Mapped[str] = mapped_column(String(20), default="booking")
    appliance_problem: Mapped[str | None] = mapped_column(Text)
    address_landmark: Mapped[str | None] = mapped_column(Text)
    call_attempts: Mapped[int] = mapped_column(Integer, default=0)
    next_call_after: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # Only the newest call may change this visit. Late input from an old call is refused.
    active_call_id: Mapped[str | None] = mapped_column(String(36))

    customer: Mapped[Customer] = relationship()


class TechnicianSchedule(Timestamps, Base):
    """Which technician does which visit, and when."""

    __tablename__ = "technician_schedule"
    __table_args__ = (
        # No double booking, even if two requests arrive at the same moment.
        UniqueConstraint("technician_id", "visit_date", "time_slot", name="uq_technician_slot"),
        # A technician can be booked only in a slot listed in their availability.
        ForeignKeyConstraint(
            ["technician_id", "visit_date", "time_slot"],
            ["technician_availability.technician_id", "technician_availability.visit_date",
             "technician_availability.time_slot"],
            name="fk_schedule_within_availability",
        ),
        one_of("status", ("held", "confirmed"), "ck_schedule_status"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    technician_id: Mapped[str] = mapped_column(ForeignKey("technicians.id"))
    visit_date: Mapped[date] = mapped_column(Date)
    time_slot: Mapped[str] = mapped_column(String(11))
    appointment_id: Mapped[str] = mapped_column(ForeignKey("appointments.id"), unique=True)
    # held = the slot is reserved, but the visit is not confirmed.
    status: Mapped[str] = mapped_column(String(20), default="held")
    reason: Mapped[str | None] = mapped_column(Text)


class WaitingListEntry(Timestamps, Base):
    __tablename__ = "waiting_list"
    __table_args__ = (
        one_of("status", ("waiting", "offered", "booked", "declined"), "ck_waiting_status"),
        Index("ix_waiting_status_position", "status", "position"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    customer_id: Mapped[str] = mapped_column(ForeignKey("customers.id"), unique=True)
    position: Mapped[int] = mapped_column(Integer, unique=True)
    appliance: Mapped[str] = mapped_column(String(50))
    acceptable_slots: Mapped[list[str]] = mapped_column(ARRAY(String(11)))
    status: Mapped[str] = mapped_column(String(20), default="waiting")

    customer: Mapped[Customer] = relationship()


class CallResponse(Base):
    """One row per customer response, including silence and wrong keys."""

    __tablename__ = "call_responses"
    __table_args__ = (
        one_of("response_type", ("keypress", "speech", "no_answer", "call_dropped", "blocked"),
               "ck_response_type"),
        Index("ix_call_responses_call", "call_id"),
        Index("ix_call_responses_customer", "customer_id", "created_at"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    call_id: Mapped[str] = mapped_column(String(36))
    customer_id: Mapped[str] = mapped_column(ForeignKey("customers.id"))
    appointment_id: Mapped[str] = mapped_column(ForeignKey("appointments.id"))
    attempt: Mapped[int] = mapped_column(Integer)
    response_type: Mapped[str] = mapped_column(String(20))
    raw_input: Mapped[str | None] = mapped_column(Text)
    interpreted_as: Mapped[str] = mapped_column(String(40))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class DoNotCall(Base):
    __tablename__ = "do_not_call"

    customer_id: Mapped[str] = mapped_column(ForeignKey("customers.id"), primary_key=True)
    call_id: Mapped[str] = mapped_column(String(36))
    customer_words: Mapped[str] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
