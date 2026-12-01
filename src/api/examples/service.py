"""The example's business logic. It knows nothing about HTTP or Farther Shore."""

from dataclasses import dataclass

from api.domain import DomainError

MAX_MESSAGE_LENGTH = 280


@dataclass(frozen=True)
class Greeting:
    """The result of the example operation.

    Attributes:
        message: The message to return.
        units: How many usage units the operation used.
    """

    message: str
    units: int


def greet(message: str) -> Greeting:
    """Return the caller's message, and what producing it used.

    Raises:
        DomainError: The message is longer than the business allows.
    """
    if len(message) > MAX_MESSAGE_LENGTH:
        raise DomainError(
            "message_too_long", f"a message may have at most {MAX_MESSAGE_LENGTH} characters"
        )
    return Greeting(message=message.strip() or "Hello", units=1)
