"""The application factory: builds the app and wires its dependencies."""

import asyncio
import logging
import os
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager, suppress
from typing import Any

from farthershore_backend import Client, FartherShoreError
from farthershore_backend.fastapi import FartherShoreMiddleware, routes
from fastapi import FastAPI

from api import health
from api.config import Settings, get_settings
from api.errors import install_error_handlers
from api.examples.router import router as examples_router
from api.logs import LOGGER, configure_logging

logger = logging.getLogger(LOGGER)
_RETRY_SECONDS = (1, 2, 5, 10)


def create_app(settings: Settings | None = None, fs: Client | None = None) -> FastAPI:
    """Build the API.

    Nothing is created at import: the settings and the Farther Shore client
    are made here, or passed in by a test.

    Everything except the health routes is behind the Farther Shore
    middleware, so a handler only ever sees requests the gateway signed.
    """
    settings = settings or get_settings()
    configure_logging(settings.log_level)
    if fs is None:
        fs = _client(settings)

    # Why /readyz is not ready: startup and shutdown below tell it.
    readiness = health.Readiness()

    api = FastAPI(title="API")
    # FastAPI runs the middleware added last first. Add your own above this
    # line, so that this one stays outermost and verifies before any other runs.
    api.add_middleware(FartherShoreMiddleware, client=fs)
    api.include_router(examples_router)
    install_error_handlers(api)

    @asynccontextmanager
    async def lifespan(_: FastAPI) -> AsyncIterator[None]:
        # The port is open before the configuration loads, so /healthz
        # answers even when the secret key is wrong. /readyz answers 503 with
        # a one-word cause and every other route refuses requests until it
        # has loaded.
        loading = asyncio.create_task(_load(fs, api, readiness))
        yield
        readiness.stop()
        loading.cancel()
        with suppress(asyncio.CancelledError):
            await loading
        # Usage reported after a response started may still be on its way.
        # The server has already given requests in flight their part of the
        # shutdown time; this is the part kept for usage.
        delivered = await fs.close_async(timeout=settings.usage_timeout_seconds)
        if not delivered:
            logger.warning("stopped before all usage was delivered")

    app = FastAPI(lifespan=lifespan, docs_url=None, redoc_url=None, openapi_url=None)
    app.state.fs = fs
    app.state.readiness = readiness
    app.include_router(health.router)
    app.mount("/", api)
    return app


def _client(settings: Settings) -> Client:
    """Build the Farther Shore client from the settings, every option in code.

    With no backend and environment in the settings, it serves every
    environment the secret key serves.
    """
    options: dict[str, Any] = {}
    if settings.fs_core_url is not None:
        options["api_url"] = settings.fs_core_url
    return Client(
        secret_key=settings.fs_secret_key,
        backend=settings.fs_backend,
        environment=settings.fs_environment,
        instance_id=_instance_id(settings),
        **options,
    )


def _instance_id(settings: Settings) -> str | None:
    """Name this process: the host, and the worker when there are several."""
    if settings.hostname is None or settings.workers == 1:
        return settings.hostname
    return f"{settings.hostname}-{os.getpid()}"


async def _load(fs: Client, api: FastAPI, readiness: health.Readiness) -> None:
    """Load the Farther Shore configuration, retrying until it succeeds.

    Each attempt's outcome is told to ``readiness``, so ``/readyz`` can name
    why the service is not ready.
    """
    attempt = 0
    while True:
        try:
            result = await fs.ready_async(routes(api))
        except FartherShoreError as error:
            readiness.load_failed(error)
            delay = _RETRY_SECONDS[min(attempt, len(_RETRY_SECONDS) - 1)]
            logger.error(
                "Farther Shore is not ready", extra={"error": error.code, "retry_in": delay}
            )
            attempt += 1
            await asyncio.sleep(delay)
            continue
        readiness.loaded()
        routes_in_sync = None
        if result is not None:
            routes_in_sync = result.in_sync
        logger.info("Farther Shore is ready", extra={"routes_in_sync": routes_in_sync})
        return
