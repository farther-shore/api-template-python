"""The application factory: builds the app and wires its dependencies."""

import asyncio
import logging
import os
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager, suppress

from farthershore_backend import Client, FartherShoreError
from farthershore_backend.fastapi import FartherShoreMiddleware, routes
from fastapi import FastAPI

from api import health
from api.config import Settings, get_settings
from api.errors import install_error_handlers
from api.examples.router import router as examples_router
from api.logs import configure_logging

logger = logging.getLogger("api")
_RETRY_SECONDS = (1, 2, 5, 10)
# How long a stopping service waits for usage still being delivered.
_DELIVERY_TIMEOUT_SECONDS = 10


def create_app(settings: Settings | None = None, fs: Client | None = None) -> FastAPI:
    """Build the API.

    Nothing is created at import: the settings and the Farther Shore client
    are made here, or passed in by a test.

    Everything except the health routes is behind the Farther Shore
    middleware, so a handler only ever sees requests the gateway signed.
    """
    settings = settings or get_settings()
    configure_logging(settings.log_level)
    # This serves every environment the secret key serves. For a deployment
    # that serves one, add for example environments=[Environments.production()].
    fs = fs or Client(
        settings.fs_secret_key,
        api_url=settings.fs_core_url,
        instance_id=_instance_id(settings),
    )

    api = FastAPI(title="API")
    api.add_middleware(FartherShoreMiddleware, client=fs)
    api.include_router(examples_router)
    install_error_handlers(api)

    @asynccontextmanager
    async def lifespan(_: FastAPI) -> AsyncIterator[None]:
        # The port is open before the configuration loads, so /healthz
        # answers even when the secret key is wrong. /readyz answers 503 and
        # every other route refuses requests until it has loaded.
        loading = asyncio.create_task(_load(fs, api))
        yield
        loading.cancel()
        with suppress(asyncio.CancelledError):
            await loading
        # Usage reported after a response started may still be on its way.
        delivered = await fs.close_async(timeout=_DELIVERY_TIMEOUT_SECONDS)
        if not delivered:
            logger.warning("stopped before all usage was delivered")

    app = FastAPI(lifespan=lifespan, docs_url=None, redoc_url=None, openapi_url=None)
    app.state.fs = fs
    app.include_router(health.router)
    app.mount("/", api)
    return app


def _instance_id(settings: Settings) -> str | None:
    """Name this process: the host, and the worker when there are several."""
    if settings.hostname is None or settings.workers == 1:
        return settings.hostname
    return f"{settings.hostname}-{os.getpid()}"


async def _load(fs: Client, api: FastAPI) -> None:
    """Load the Farther Shore configuration, retrying until it succeeds."""
    attempt = 0
    while True:
        try:
            result = await fs.ready_async(routes(api))
        except FartherShoreError as error:
            delay = _RETRY_SECONDS[min(attempt, len(_RETRY_SECONDS) - 1)]
            logger.error(
                "Farther Shore is not ready", extra={"error": error.code, "retry_in": delay}
            )
            attempt += 1
            await asyncio.sleep(delay)
            continue
        logger.info(
            "Farther Shore is ready",
            extra={"routes_in_sync": None if result is None else result.in_sync},
        )
        return
