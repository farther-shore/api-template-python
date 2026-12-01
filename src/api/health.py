"""Liveness and readiness. Both are open: they answer without the gateway."""

from fastapi import APIRouter, Request, Response

router = APIRouter(include_in_schema=False)


@router.get("/healthz")
async def healthz() -> dict[str, bool]:
    """Say the process is alive. It checks nothing, so it never restarts a healthy pod."""
    return {"ok": True}


@router.get("/readyz")
async def readyz(request: Request, response: Response) -> dict[str, bool]:
    """Say whether the service can verify requests yet."""
    ready: bool = request.app.state.fs.is_ready
    response.status_code = 200 if ready else 503
    return {"ready": ready}
