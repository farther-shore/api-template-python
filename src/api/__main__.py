"""Start the server: ``python -m api``."""

import uvicorn

from api.config import get_settings
from api.logs import configure_logging


def main() -> None:
    """Run the server until it is told to stop."""
    settings = get_settings()
    configure_logging(settings.log_level)
    uvicorn.run(
        "api.main:create_app",
        factory=True,
        host="0.0.0.0",
        port=settings.port,
        workers=settings.workers,
        log_config=None,
        timeout_graceful_shutdown=settings.shutdown_timeout_seconds,
    )


if __name__ == "__main__":
    main()
