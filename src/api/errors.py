"""One error shape for the whole API: ``{"error": "<code>"}``.

It is the shape the Farther Shore middleware uses when it refuses a request,
so a caller handles every failure the same way. A refusal that has something
to explain adds a ``message``.
"""

import logging
from http import HTTPStatus

from farthershore_backend import ErrorCode
from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException

from api.domain import DomainError
from api.logs import LOGGER

logger = logging.getLogger(LOGGER)

INVALID_REQUEST = "invalid_request"
"""The code of a request whose path or query does not match the route's schema."""

_BODY = "body"
"""Where FastAPI says a problem is when it is in the request body."""


def install_error_handlers(app: FastAPI) -> None:
    """Answer every error the app raises in the API's error shape."""

    @app.exception_handler(DomainError)
    async def domain_error(_: Request, error: DomainError) -> JSONResponse:
        return JSONResponse({"error": error.code, "message": str(error)}, status_code=422)

    @app.exception_handler(RequestValidationError)
    async def invalid_request(_: Request, error: RequestValidationError) -> JSONResponse:
        problems = error.errors()
        message = "; ".join(
            f"{'.'.join(str(part) for part in item['loc'])}: {item['msg']}" for item in problems
        )
        # A body that is not the JSON the route takes is answered like the
        # SDK's own refusals of a body: 400, with the SDK's code.
        if all(tuple(item["loc"][:1]) == (_BODY,) for item in problems):
            return JSONResponse(
                {"error": ErrorCode.INVALID_JSON.value, "message": message}, status_code=400
            )
        return JSONResponse({"error": INVALID_REQUEST, "message": message}, status_code=422)

    @app.exception_handler(HTTPException)
    async def http_error(_: Request, error: HTTPException) -> JSONResponse:
        code = HTTPStatus(error.status_code).phrase.lower().replace(" ", "_")
        return JSONResponse({"error": code}, status_code=error.status_code, headers=error.headers)

    @app.exception_handler(Exception)
    async def unexpected(request: Request, error: Exception) -> JSONResponse:
        logger.error("unhandled error", exc_info=error, extra={"path": request.url.path})
        return JSONResponse({"error": ErrorCode.INTERNAL_ERROR.value}, status_code=500)
