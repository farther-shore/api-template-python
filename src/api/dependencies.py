"""What routes ask for. Each alias is a dependency FastAPI resolves per request."""

from typing import Annotated

from farthershore_backend import Subject, require_member
from farthershore_backend.fastapi import Caller
from fastapi import Depends

__all__ = ["Caller", "Member"]


def _member(fs: Caller) -> Subject:
    return require_member(fs)


Member = Annotated[Subject, Depends(_member)]
"""The signed-in member making the request. A service account gets 403."""
