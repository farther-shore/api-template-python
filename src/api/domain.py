"""What every feature's business logic shares. It knows nothing about HTTP."""


class DomainError(Exception):
    """A request the business rules refuse.

    Attributes:
        code: A stable, machine-readable reason.
    """

    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code
