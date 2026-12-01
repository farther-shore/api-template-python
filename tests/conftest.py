from collections.abc import Iterator

import pytest
from farthershore_backend.testing import FakePlatform
from starlette.testclient import TestClient

from api.config import Settings
from api.main import create_app


@pytest.fixture
def platform() -> FakePlatform:
    """A stand-in for Farther Shore: it signs requests and records usage."""
    return FakePlatform()


@pytest.fixture
def client(platform: FakePlatform) -> Iterator[TestClient]:
    """The API, started and stopped around each test, with no network."""
    settings = Settings(FS_SECRET_KEY=platform.secret_key)
    with TestClient(create_app(settings, platform.client())) as client:
        yield client
