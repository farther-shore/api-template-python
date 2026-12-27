"""Structured logs: one JSON object per line on stderr."""

import json
import logging
import sys
from datetime import UTC, datetime
from typing import Any

from api.health import HEALTH_PATH, PROBE_METHODS, READY_PATH

LOGGER = "api"
"""The name of the service's own logger."""

_ACCESS_LOGGER = "uvicorn.access"
# Where the server's access-log record carries the request's method and path.
_ACCESS_METHOD = 1
_ACCESS_PATH = 2
_PROBE_METHODS = frozenset(PROBE_METHODS)
_PROBE_PATHS = frozenset({HEALTH_PATH, READY_PATH})

_STANDARD = frozenset(logging.makeLogRecord({}).__dict__) | {"message", "asctime", "color_message"}


class JsonFormatter(logging.Formatter):
    """Formats a record as one line of JSON, with any extra fields it carries."""

    def format(self, record: logging.LogRecord) -> str:
        """Return the record as a JSON object."""
        entry: dict[str, Any] = {
            key: value for key, value in record.__dict__.items() if key not in _STANDARD
        }
        # The standard fields go last, so an extra of the same name cannot replace them.
        entry.update(
            time=datetime.fromtimestamp(record.created, UTC).isoformat(timespec="milliseconds"),
            level=record.levelname.lower(),
            logger=record.name,
            message=record.getMessage(),
        )
        if record.exc_info:
            entry["exception"] = self.formatException(record.exc_info)
        if record.stack_info:
            entry["stack"] = self.formatStack(record.stack_info)
        return json.dumps({key: _plain(value) for key, value in entry.items()}, default=str)


class ProbeFilter(logging.Filter):
    """Keeps the two probes out of the request log: a host calls them every few seconds."""

    def filter(self, record: logging.LogRecord) -> bool:
        """Return whether the record is anything but a request for a probe."""
        fields = record.args
        if not isinstance(fields, tuple) or len(fields) <= _ACCESS_PATH:
            return True
        path = str(fields[_ACCESS_PATH]).partition("?")[0]
        return not (fields[_ACCESS_METHOD] in _PROBE_METHODS and path in _PROBE_PATHS)


def _plain(value: Any) -> Any:
    """Return the value if it can be written as JSON, otherwise its text."""
    try:
        json.dumps(value, default=str)
    except (TypeError, ValueError):
        return repr(value)
    return value


def configure_logging(level: str) -> None:
    """Send every log, the server's included, to stderr as JSON."""
    handler = logging.StreamHandler(sys.stderr)
    handler.setFormatter(JsonFormatter())
    root = logging.getLogger()
    root.handlers[:] = [handler]
    root.setLevel(level)
    for name in ("uvicorn", "uvicorn.error", _ACCESS_LOGGER):
        server = logging.getLogger(name)
        server.handlers.clear()
        server.propagate = True
    # Replaced, not added: the logging is configured again in each worker.
    logging.getLogger(_ACCESS_LOGGER).filters[:] = [ProbeFilter()]
