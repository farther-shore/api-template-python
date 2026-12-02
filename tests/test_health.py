from farthershore_backend import ErrorCode, HTTPRequest, HTTPResponse
from farthershore_backend.testing import FakePlatform
from starlette.testclient import TestClient

from api.config import Settings
from api.main import create_app


def test_liveness_and_readiness_are_open(client: TestClient) -> None:
    assert (client.get("/healthz").status_code, client.get("/healthz").json()) == (
        200,
        {"ok": True},
    )
    ready = client.get("/readyz")
    assert (ready.status_code, ready.json()) == (200, {"ready": True})


def test_not_ready_until_the_configuration_loads(platform: FakePlatform) -> None:
    def unreachable(request: HTTPRequest) -> HTTPResponse:
        raise OSError("connection refused")

    settings = Settings(FS_SECRET_KEY=platform.secret_key)
    with TestClient(create_app(settings, platform.client(http_client=unreachable))) as client:
        assert client.get("/healthz").status_code == 200
        ready = client.get("/readyz")
        assert (ready.status_code, ready.json()) == (503, {"ready": False})
        assert client.post("/v1/example").json() == {"error": ErrorCode.MISSING_SIGNATURE}


def test_the_service_reports_itself_ready_and_stopping(platform: FakePlatform) -> None:
    calls: list[str] = []

    def recording(request: HTTPRequest) -> HTTPResponse:
        calls.append(request.url.rsplit("/", 1)[-1])
        return platform.transport(request)

    settings = Settings(FS_SECRET_KEY=platform.secret_key, HOSTNAME="pod-1")
    with TestClient(create_app(settings, platform.client(http_client=recording))) as client:
        assert client.get("/readyz").status_code == 200
    assert calls.count("health") == 2
