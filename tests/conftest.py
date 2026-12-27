import time
from collections.abc import Iterator
from http import HTTPStatus

import pytest
from farthershore_backend.testing import FakePlatform
from starlette.testclient import TestClient

from api.config import Settings
from api.main import create_app

_READY_DEADLINE_SECONDS = 5.0
_READY_POLL_SECONDS = 0.005


def wait_until_ready(client: TestClient) -> None:
    """Wait for the configuration, which loads in the background after startup."""
    deadline = time.monotonic() + _READY_DEADLINE_SECONDS
    while client.get("/readyz").status_code != HTTPStatus.OK:
        if time.monotonic() > deadline:
            raise AssertionError("the service did not become ready")
        time.sleep(_READY_POLL_SECONDS)


def wait_until_not_ready_with(client: TestClient, code: str) -> None:
    """Wait for ``/readyz`` to name ``code``, which it does once a load has failed.

    Until then the only thing it may say is that the service is starting.
    """
    deadline = time.monotonic() + _READY_DEADLINE_SECONDS
    while True:
        response = client.get("/readyz")
        assert response.status_code == HTTPStatus.SERVICE_UNAVAILABLE
        if response.json() == {"ready": False, "error": code}:
            return
        assert response.json() == {"ready": False, "error": "starting"}
        if time.monotonic() > deadline:
            raise AssertionError(f"the service never said {code}")
        time.sleep(_READY_POLL_SECONDS)


@pytest.fixture
def platform() -> FakePlatform:
    """A stand-in for Farther Shore: it signs requests and records usage."""
    return FakePlatform()


@pytest.fixture
def client(platform: FakePlatform) -> Iterator[TestClient]:
    """The API, started and stopped around each test, with no network."""
    settings = Settings(FS_SECRET_KEY=platform.secret_key)
    with TestClient(create_app(settings, platform.client())) as client:
        wait_until_ready(client)
        yield client
