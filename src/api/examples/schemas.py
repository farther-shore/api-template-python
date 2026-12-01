"""What the example route accepts and returns."""

from pydantic import BaseModel, ConfigDict, Field


class ExampleRequest(BaseModel):
    """The body of ``POST /v1/example``."""

    model_config = ConfigDict(extra="forbid")

    message: str = "Hello"


class ExampleResponse(BaseModel):
    """The answer of ``POST /v1/example``."""

    message: str
    member_id: str = Field(serialization_alias="memberId")
    org: str
    plan_id: str = Field(serialization_alias="planId")
