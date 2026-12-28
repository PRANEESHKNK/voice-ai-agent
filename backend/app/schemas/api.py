"""Request bodies. FastAPI rejects anything that does not fit, with status 422."""

from typing import Annotated, Literal

from pydantic import BaseModel, Field, StringConstraints, model_validator

Text = Annotated[str, StringConstraints(strip_whitespace=True, max_length=500)]


class StartCall(BaseModel):
    customer_id: Annotated[str, StringConstraints(pattern=r"^[A-Z]\d{3}$")]


class CustomerReply(BaseModel):
    type: Literal["keypress", "speech", "no_answer"]
    value: Text = ""

    @model_validator(mode="after")
    def value_fits_type(self) -> "CustomerReply":
        if self.type == "keypress" and not (len(self.value) == 1 and self.value in "0123456789*#"):
            raise ValueError("A keypress must be one of 0-9, * or #")
        if self.type == "speech" and not self.value:
            raise ValueError("A spoken reply cannot be empty")
        if self.type == "no_answer":
            self.value = ""
        return self


class Question(BaseModel):
    question: Annotated[str, StringConstraints(strip_whitespace=True, min_length=2, max_length=300)]


class ResolveHandoff(BaseModel):
    action: Literal["book", "cancel"]
    time_slot: Literal["10:00-12:00", "12:00-14:00", "14:00-16:00", "16:00-18:00"] | None = None
    note: Text = Field(default="")
