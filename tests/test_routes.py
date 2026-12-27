"""The startup comparison sees the routes this service really serves."""

from farthershore_backend.fastapi import routes
from farthershore_backend.testing import FakePlatform

from api.config import Settings
from api.main import create_app


def test_the_routes_compared_at_startup_include_the_example(platform: FakePlatform) -> None:
    app = create_app(Settings(FS_SECRET_KEY=platform.secret_key), platform.client())
    # The health routes are the service's own: no business declares them.
    assert routes(app) == [("POST", "/v1/example")]
