"""Liveness and readiness. Both are open: they answer without the gateway."""

from enum import StrEnum
from http import HTTPStatus

from farthershore_backend import ErrorCode, FartherShoreError
from fastapi import APIRouter, Request, Response

HEALTH_PATH = "/healthz"
"""The liveness probe."""

READY_PATH = "/readyz"
"""The readiness probe."""

PROBE_METHODS = ("GET", "HEAD")
"""The methods a probe answers. Any other is a request like any other path's."""


class NotReadyCode(StrEnum):
    """Every ``error`` a not-ready ``GET /readyz`` can carry.

    The probe is open, so it says one of these words and nothing else: the
    reason in full is in the log. The Node, Go and Rust templates answer the
    same words for the same causes.
    """

    STARTING = "starting"
    """The first attempt to load the configuration has not finished."""

    KEY_REJECTED = "key_rejected"
    """The platform refused the secret key."""

    STOPPING = "stopping"
    """The process was told to stop."""

    UNAVAILABLE = "unavailable"
    """Anything else: the platform could not be reached, or refused the load."""


class Readiness:
    """What startup and shutdown tell the readiness probe.

    The SDK alone decides whether the service is ready; this only remembers
    why it is not.
    """

    def __init__(self) -> None:
        self._cause = NotReadyCode.STARTING
        self._stopping = False

    def load_failed(self, error: FartherShoreError) -> None:
        """Record that an attempt to load the configuration failed."""
        self._cause = NotReadyCode.UNAVAILABLE
        if error.code == ErrorCode.INVALID_TOKEN:
            self._cause = NotReadyCode.KEY_REJECTED

    def loaded(self) -> None:
        """Record that the configuration loaded.

        If the SDK says it is not ready after this, the cause is none of the
        ones startup can name.
        """
        self._cause = NotReadyCode.UNAVAILABLE

    def stop(self) -> None:
        """Record that the process was told to stop. There is no way back."""
        self._stopping = True

    def not_ready(self, sdk_ready: bool) -> NotReadyCode | None:
        """Say why the service is not ready, or ``None`` when it is.

        Args:
            sdk_ready: Whether the SDK has loaded its configuration.
        """
        if self._stopping:
            return NotReadyCode.STOPPING
        if sdk_ready:
            return None
        return self._cause


router = APIRouter(include_in_schema=False)


@router.api_route(HEALTH_PATH, methods=list(PROBE_METHODS))
async def healthz() -> dict[str, bool]:
    """Say the process is alive. It checks nothing, so it never restarts a healthy pod."""
    return {"ok": True}


@router.api_route(READY_PATH, methods=list(PROBE_METHODS))
async def readyz(request: Request, response: Response) -> dict[str, bool | str]:
    """Say whether the service can verify requests yet, and if not, why in one word."""
    readiness: Readiness = request.app.state.readiness
    code = readiness.not_ready(request.app.state.fs.is_ready)
    if code is None:
        return {"ready": True}
    response.status_code = HTTPStatus.SERVICE_UNAVAILABLE
    return {"ready": False, "error": code.value}
