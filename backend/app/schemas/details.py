"""Structured outputs. The LLM must answer in these shapes, and Pydantic checks it."""

from typing import Literal

from pydantic import BaseModel, Field, field_validator

from app.config.settings import TIME_SLOTS

Language = Literal["English", "Hindi"]
DetailField = Literal["appliance_problem", "address_landmark", "preferred_time_slot"]
DETAIL_FIELDS: tuple[DetailField, ...] = (
    "appliance_problem", "address_landmark", "preferred_time_slot",
)

Intent = Literal[
    "confirm",           # agrees, or says yes
    "decline",           # says no without giving a reason
    "cancel",
    "reschedule",
    "not_home",          # takes back a confirmation: will not be there
    "opt_out",           # do not call me again
    "request_human",
    "ask_question",
    "provide_details",   # describes the problem, the address or a time
    "unclear",
]


class IntentResult(BaseModel):
    """What the customer wants from this one reply."""

    intent: Intent = Field(description="The single best label for the customer's reply")
    language: Language = Field(description="Hindi also covers Hindi typed in Latin letters")


class ExtractedReply(BaseModel):
    """Facts found in one customer reply. Anything the customer did not say stays null."""

    appliance_problem: str | None = Field(
        default=None, description="The fault, in short English. Null if no fault was described.")
    address_landmark: str | None = Field(
        default=None, description="The landmark, in the customer's own words. Null if not given.")
    time_phrase: str | None = Field(
        default=None, description="The exact words about time, copied from the reply. Null if none.")
    preferred_time_slot: str | None = Field(
        default=None,
        description="One of 10:00-12:00, 12:00-14:00, 14:00-16:00, 16:00-18:00. "
                    "Null if the time is vague or missing.")
    language: Language = "English"
    is_emergency: bool = Field(
        default=False, description="Burning smell, smoke, sparks, fire, gas leak or electric shock")
    confidence: float = Field(default=0.5, ge=0, le=1)

    @field_validator("preferred_time_slot")
    @classmethod
    def only_real_slots(cls, value: str | None) -> str | None:
        # A made-up slot counts as "not given", so the agent asks again.
        return value if value in TIME_SLOTS else None

    @field_validator("appliance_problem", "address_landmark", "time_phrase")
    @classmethod
    def blank_is_missing(cls, value: str | None) -> str | None:
        if value is None or value.strip().lower() in {"", "null", "none", "unknown", "n/a"}:
            return None
        return value.strip()


class CustomerDetails(BaseModel):
    """The final JSON of the Detail Agent, in the format the assignment asks for."""

    customer_id: str
    appliance_problem: str | None = None
    address_landmark: str | None = None
    preferred_time_slot: str | None = None
    language: Language = "English"
    urgency: Literal["normal", "urgent"] = "normal"
    confidence: float = Field(default=0.0, ge=0, le=1)
    requires_human: bool = False
    missing_fields: list[DetailField] = Field(default_factory=lambda: list(DETAIL_FIELDS))


class GroundedAnswer(BaseModel):
    """An answer that may use only the retrieved documents."""

    answerable: bool = Field(description="True only if the documents state the answer")
    answer: str = Field(description="Short answer in the customer's language, or an empty string")
    source_ids: list[str] = Field(default_factory=list, description="IDs of the documents used")
