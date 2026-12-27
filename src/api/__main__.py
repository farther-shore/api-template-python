"""Start the server: ``python -m api``."""

from typing import NoReturn

import uvicorn
from farthershore_backend import ConfigurationError
from pydantic import ValidationError

from api.config import Settings, get_settings, problems
from api.logs import configure_logging
from api.main import _client


def main() -> None:
    """Run the server until it is told to stop."""
    settings = _settings_or_exit()
    configure_logging(settings.log_level)
    uvicorn.run(
        "api.main:create_app",
        factory=True,
        host=settings.host,
        port=settings.port,
        workers=settings.workers,
        log_config=None,
        timeout_graceful_shutdown=settings.request_timeout_seconds,
    )


def _settings_or_exit() -> Settings:
    """Return the settings, or stop with one line for each problem with them.

    A problem stops the process here, before it listens. The Farther Shore
    client is built once and closed, so an option it refuses is found here too
    and not inside the server. Building it makes no network call.
    """
    try:
        settings = get_settings()
        _client(settings).close()
    except ValidationError as error:
        _exit_with(problems(error))
    except ConfigurationError as error:
        _exit_with([error.message])
    return settings


def _exit_with(found: list[str]) -> NoReturn:
    """Stop with a non-zero status, each problem on its own line of standard error.

    No traceback: a deploy log shows only what to fix.
    """
    lines = [f"api: {problem}" for problem in found]
    raise SystemExit("\n".join(lines))


if __name__ == "__main__":
    main()
