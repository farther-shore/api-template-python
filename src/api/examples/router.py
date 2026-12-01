"""The example's routes: HTTP in, business logic, usage out."""

from farthershore_backend import Usage
from fastapi import APIRouter

from api.dependencies import Caller, Member
from api.examples import service
from api.examples.schemas import ExampleRequest, ExampleResponse

router = APIRouter(prefix="/v1", tags=["example"])


@router.post("/example")
async def create_example(
    fs: Caller, member: Member, body: ExampleRequest | None = None
) -> ExampleResponse:
    """Answer a signed-in member, and report what the request used.

    The usage rides the response as signed headers: no network call is made.
    """
    greeting = service.greet((body or ExampleRequest()).message)
    fs.report(Usage("example_units", {"example_units": greeting.units}))
    assert fs.principal is not None and fs.signed_context is not None
    return ExampleResponse(
        message=greeting.message,
        member_id=member.member_id or "",
        org=fs.principal.org_id,
        plan_id=fs.signed_context.compiled_plan_id,
    )
