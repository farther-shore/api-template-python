"""What the example route accepts and returns."""

from pydantic import BaseModel, Field


class ExampleRequest(BaseModel):
    """The body of ``POST /v1/example``. Fields it does not know are ignored."""

    message: str | None = None


class ExampleResponse(BaseModel):
    """The answer of ``POST /v1/example``."""

    message: str
    member_id: str = Field(serialization_alias="memberId")
    org: str
    plan_id: str = Field(serialization_alias="planId")
