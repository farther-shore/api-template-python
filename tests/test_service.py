import pytest

from api.domain import DomainError
from api.examples import service


def test_greet_uses_one_unit() -> None:
    assert service.greet("Hi") == service.Greeting(message="Hi", units=1)
    assert service.greet("   ").message == "Hello"


def test_greet_refuses_a_long_message() -> None:
    with pytest.raises(DomainError) as refused:
        service.greet("x" * (service.MAX_MESSAGE_LENGTH + 1))
    assert refused.value.code == "message_too_long"
