"""The example's routes: HTTP in, business logic, usage out."""

from farthershore_backend import Usage
from fastapi import APIRouter

from api.dependencies import Caller, Member
from api.examples import service
from api.examples.schemas import ExampleRequest, ExampleResponse

router = APIRouter(prefix="/v1", tags=["example"])

EXAMPLE_UNITS = "example_units"
"""The meter the example reports, and its one measure, as the business declares them."""


@router.post("/example")
async def create_example(
    caller: Caller, member: Member, body: ExampleRequest | None = None
) -> ExampleResponse:
    """Answer a signed-in member, and report what the request used.

    The usage rides the response as signed headers: no network call is made.
    """
    greeting = service.greet((body or ExampleRequest()).message)
    caller.report(Usage(meter=EXAMPLE_UNITS, values={EXAMPLE_UNITS: greeting.units}))
    return ExampleResponse(
        message=greeting.message,
        member_id=member.member_id or "",
        org=caller.principal.org_id,
        plan_id=caller.signed_context.compiled_plan_id,
    )
