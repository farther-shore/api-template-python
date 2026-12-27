import threading

from farthershore_backend import ErrorCode, FartherShoreError, HTTPRequest, HTTPResponse
from farthershore_backend.testing import FakePlatform, member
from starlette.testclient import TestClient
from tests.conftest import wait_until_not_ready_with, wait_until_ready

from api.config import Settings
from api.health import NotReadyCode, Readiness
from api.main import create_app


def test_liveness_and_readiness_are_open(client: TestClient) -> None:
    assert (client.get("/healthz").status_code, client.get("/healthz").json()) == (
        200,
        {"ok": True},
    )
    ready = client.get("/readyz")
    assert (ready.status_code, ready.json()) == (200, {"ready": True})


def test_a_probe_answers_head_like_get(client: TestClient) -> None:
    assert client.head("/healthz").status_code == 200
    assert client.head("/readyz").status_code == 200


def test_a_signed_request_for_a_probe_path_with_another_method_is_answered_404(
    platform: FakePlatform, client: TestClient
) -> None:
    for path in ("/healthz", "/readyz"):
        headers = platform.sign("POST", path, caller=member("org_1", "mem_1"))
        response = client.post(path, headers=headers)
        assert (response.status_code, response.json()) == (404, {"error": "not_found"}), path


def test_not_ready_until_the_configuration_loads(platform: FakePlatform) -> None:
    def unreachable(request: HTTPRequest) -> HTTPResponse:
        raise OSError("connection refused")

    settings = Settings(FS_SECRET_KEY=platform.secret_key)
    with TestClient(create_app(settings, platform.client(http_client=unreachable))) as client:
        assert client.get("/healthz").status_code == 200
        wait_until_not_ready_with(client, "unavailable")
        ready = client.get("/readyz")
        assert (ready.status_code, ready.json()) == (503, {"ready": False, "error": "unavailable"})
        assert client.head("/readyz").status_code == 503
        assert client.post("/v1/example").json() == {"error": ErrorCode.MISSING_SIGNATURE}


def test_readyz_says_starting_until_the_first_attempt_ends(platform: FakePlatform) -> None:
    answer = threading.Event()

    def held(request: HTTPRequest) -> HTTPResponse:
        # Bounded, so a failed assertion below cannot hang the run.
        answer.wait(timeout=30)
        return platform.transport(request)

    settings = Settings(FS_SECRET_KEY=platform.secret_key)
    with TestClient(create_app(settings, platform.client(http_client=held))) as client:
        try:
            ready = client.get("/readyz")
            assert (ready.status_code, ready.json()) == (503, {"ready": False, "error": "starting"})
        finally:
            answer.set()
        wait_until_ready(client)
        ready = client.get("/readyz")
        assert (ready.status_code, ready.json()) == (200, {"ready": True})


def test_readyz_says_the_secret_key_was_rejected_and_nothing_else(platform: FakePlatform) -> None:
    def rejecting(request: HTTPRequest) -> HTTPResponse:
        return HTTPResponse(
            status=401,
            headers={"content-type": "application/json"},
            body=b'{"error":{"code":"unauthorized","message":"unknown key fsrt_live_abc"}}',
        )

    settings = Settings(FS_SECRET_KEY=platform.secret_key)
    with TestClient(create_app(settings, platform.client(http_client=rejecting))) as client:
        wait_until_not_ready_with(client, "key_rejected")
        # The whole body: no message, id, URL or key fragment rides along.
        assert client.get("/readyz").json() == {"ready": False, "error": "key_rejected"}
        assert client.get("/healthz").status_code == 200


def test_readyz_says_unavailable_for_any_other_refusal(platform: FakePlatform) -> None:
    def no_backend(request: HTTPRequest) -> HTTPResponse:
        return HTTPResponse(
            status=409,
            headers={"content-type": "application/json"},
            body=b'{"error":{"code":"no_backend","message":"no backend for biz_123"}}',
        )

    settings = Settings(FS_SECRET_KEY=platform.secret_key)
    with TestClient(create_app(settings, platform.client(http_client=no_backend))) as client:
        wait_until_not_ready_with(client, "unavailable")
        assert client.get("/readyz").json() == {"ready": False, "error": "unavailable"}


def test_readyz_says_stopping_once_the_service_is_told_to_stop(platform: FakePlatform) -> None:
    settings = Settings(FS_SECRET_KEY=platform.secret_key)
    client = TestClient(create_app(settings, platform.client()))
    with client:
        wait_until_ready(client)
        assert client.get("/readyz").json() == {"ready": True}
    # The shutdown has run. The service still has its configuration, and says
    # it is stopping all the same.
    ready = client.get("/readyz")
    assert (ready.status_code, ready.json()) == (503, {"ready": False, "error": "stopping"})
    assert client.get("/healthz").status_code == 200


def test_the_not_ready_codes_are_a_closed_set() -> None:
    assert sorted(code.value for code in NotReadyCode) == [
        "key_rejected",
        "starting",
        "stopping",
        "unavailable",
    ]
    readiness = Readiness()
    assert readiness.not_ready(False) is NotReadyCode.STARTING
    readiness.load_failed(FartherShoreError(ErrorCode.INVALID_TOKEN, "rejected"))
    assert readiness.not_ready(False) is NotReadyCode.KEY_REJECTED
    readiness.load_failed(FartherShoreError(ErrorCode.JWKS_UNAVAILABLE, "unreachable"))
    assert readiness.not_ready(False) is NotReadyCode.UNAVAILABLE
    readiness.loaded()
    assert readiness.not_ready(True) is None
    assert readiness.not_ready(False) is NotReadyCode.UNAVAILABLE
    readiness.stop()
    assert readiness.not_ready(True) is NotReadyCode.STOPPING


def test_the_service_reports_itself_ready_and_stopping(platform: FakePlatform) -> None:
    calls: list[str] = []

    def recording(request: HTTPRequest) -> HTTPResponse:
        calls.append(request.url.rsplit("/", 1)[-1])
        return platform.transport(request)

    settings = Settings(FS_SECRET_KEY=platform.secret_key, HOSTNAME="pod-1")
    with TestClient(create_app(settings, platform.client(http_client=recording))) as client:
        wait_until_ready(client)
        assert client.get("/readyz").status_code == 200
    assert calls.count("health") == 2
