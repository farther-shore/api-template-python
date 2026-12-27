import pytest

from api.domain import DomainError
from api.examples import service


def test_greet_uses_one_unit() -> None:
    assert service.greet("Hi") == service.Greeting(message="Hi", units=1)
    assert service.greet("   ").message == "Hello"
    assert service.greet(None).message == "Hello"
    assert service.greet("  Hi  ").message == "Hi"


def test_greet_refuses_a_long_message() -> None:
    with pytest.raises(DomainError) as refused:
        service.greet("x" * (service.MAX_MESSAGE_LENGTH + 1))
    assert refused.value.code == "message_too_long"
    assert str(refused.value) == "message must be 280 characters or fewer"


def test_greet_measures_the_trimmed_message() -> None:
    padded = " " * 50 + "x" * service.MAX_MESSAGE_LENGTH + " " * 50
    assert service.greet(padded).message == "x" * service.MAX_MESSAGE_LENGTH
