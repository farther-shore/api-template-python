"""The example's business logic. It knows nothing about HTTP or Farther Shore."""

from dataclasses import dataclass

from api.domain import DomainError

MAX_MESSAGE_LENGTH = 280
DEFAULT_MESSAGE = "Hello"


@dataclass(frozen=True)
class Greeting:
    """The result of the example operation.

    Attributes:
        message: The message to return.
        units: How many usage units the operation used.
    """

    message: str
    units: int


def greet(message: str | None) -> Greeting:
    """Return the caller's message, and what producing it used.

    The message is trimmed. Without one, or with a blank one, the greeting is
    the default.

    Raises:
        DomainError: The trimmed message is longer than the business allows.
    """
    trimmed = (message or "").strip()
    if len(trimmed) > MAX_MESSAGE_LENGTH:
        raise DomainError(
            "message_too_long", f"message must be {MAX_MESSAGE_LENGTH} characters or fewer"
        )
    return Greeting(message=trimmed or DEFAULT_MESSAGE, units=1)
