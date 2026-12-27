from farthershore_backend import MAX_BODY_BYTES, ErrorCode
from farthershore_backend.testing import FakePlatform, member, service
from starlette.testclient import TestClient

from api.examples.router import EXAMPLE_UNITS

JSON = {"content-type": "application/json"}


def post(client: TestClient, platform: FakePlatform, body: bytes = b"", **sign):
    headers = platform.sign("POST", "/v1/example", body=body, **sign)
    if body:
        headers.update(JSON)
    return client.post("/v1/example", content=body, headers=headers)


def test_a_member_gets_an_answer_and_one_unit_is_reported(
    platform: FakePlatform, client: TestClient
) -> None:
    response = post(client, platform, b'{"message":"Hi"}', caller=member("org_1", "mem_1"))
    assert response.status_code == 200
    assert response.json() == {
        "message": "Hi",
        "memberId": "mem_1",
        "org": "org_1",
        "planId": "plan_test",
    }
    assert platform.header_usage(response.headers) == {EXAMPLE_UNITS: {EXAMPLE_UNITS: 1}}


def test_the_body_is_optional(platform: FakePlatform, client: TestClient) -> None:
    response = post(client, platform, caller=member("org_1", "mem_1"))
    assert (response.status_code, response.json()["message"]) == (200, "Hello")


def test_the_message_is_trimmed_and_defaults_to_hello(
    platform: FakePlatform, client: TestClient
) -> None:
    caller = member("org_1", "mem_1")
    answers = {
        b'{"message":"  Hi  "}': "Hi",
        b'{"message":"   "}': "Hello",
        b'{"message":null}': "Hello",
        b"{}": "Hello",
        b'{"message":"Hi","extra":true}': "Hi",
    }
    for body, message in answers.items():
        response = post(client, platform, body, caller=caller)
        assert (response.status_code, response.json()["message"]) == (200, message), body


def test_unsigned_requests_are_refused(client: TestClient) -> None:
    response = client.post("/v1/example", json={"message": "Hi"})
    assert (response.status_code, response.json()) == (401, {"error": ErrorCode.MISSING_SIGNATURE})


def test_a_changed_body_is_refused(platform: FakePlatform, client: TestClient) -> None:
    headers = platform.sign(
        "POST", "/v1/example", body=b'{"message":"Hi"}', caller=member("org_1", "mem_1")
    )
    response = client.post("/v1/example", content=b'{"message":"Bye"}', headers={**headers, **JSON})
    assert (response.status_code, response.json()) == (401, {"error": ErrorCode.BODY_HASH_MISMATCH})


def test_a_caller_is_required(platform: FakePlatform, client: TestClient) -> None:
    response = post(client, platform)
    assert (response.status_code, response.json()) == (401, {"error": ErrorCode.PRINCIPAL_REQUIRED})
    assert platform.header_usage(response.headers) is None


def test_the_route_is_for_members_only(platform: FakePlatform, client: TestClient) -> None:
    response = post(client, platform, caller=service("org_1", "sa_1", "key_1"))
    assert (response.status_code, response.json()) == (
        403,
        {"error": ErrorCode.MEMBER_SUBJECT_REQUIRED},
    )
    assert platform.header_usage(response.headers) is None


def test_framework_errors_use_the_same_shape(platform: FakePlatform, client: TestClient) -> None:
    caller = member("org_1", "mem_1")
    missing = client.get("/v1/nowhere", headers=platform.sign("GET", "/v1/nowhere", caller=caller))
    assert (missing.status_code, missing.json()) == (404, {"error": "not_found"})
    wrong = client.get("/v1/example", headers=platform.sign("GET", "/v1/example", caller=caller))
    assert (wrong.status_code, wrong.json()) == (405, {"error": ErrorCode.METHOD_NOT_ALLOWED})
    assert wrong.headers["allow"] == "POST"
    assert platform.header_usage(missing.headers) is None
    assert platform.header_usage(wrong.headers) is None


def test_an_unsigned_request_is_refused_before_it_learns_what_exists(client: TestClient) -> None:
    for response in (
        client.post("/v1/nowhere"),
        client.get("/v1/example"),
        client.post("/healthz"),
        client.post("/readyz"),
        client.delete("/healthz"),
    ):
        assert (response.status_code, response.json()) == (
            401,
            {"error": ErrorCode.MISSING_SIGNATURE},
        )


def test_the_only_body_limit_is_the_sdks(platform: FakePlatform, client: TestClient) -> None:
    caller = member("org_1", "mem_1")
    large = b'{"message":"Hi","padding":"' + b"x" * (3 * 1024 * 1024) + b'"}'
    accepted = post(client, platform, large, caller=caller)
    assert (accepted.status_code, accepted.json()["message"]) == (200, "Hi")

    refused = post(client, platform, b"x" * (MAX_BODY_BYTES + 1), caller=caller)
    assert (refused.status_code, refused.json()) == (413, {"error": ErrorCode.BODY_TOO_LARGE})
    assert platform.header_usage(refused.headers) is None


def test_an_unexpected_failure_is_answered_in_the_same_shape(
    platform: FakePlatform, monkeypatch
) -> None:
    from api.config import Settings
    from api.examples import service
    from api.main import create_app

    def broken(message: str | None) -> None:
        raise RuntimeError("database is down")

    monkeypatch.setattr(service, "greet", broken)
    app = create_app(Settings(FS_SECRET_KEY=platform.secret_key), platform.client())
    with TestClient(app, raise_server_exceptions=False) as client:
        response = post(client, platform, caller=member("org_1", "mem_1"))
    assert (response.status_code, response.json()) == (500, {"error": ErrorCode.INTERNAL_ERROR})
    assert platform.header_usage(response.headers) is None


def test_errors_share_one_shape(platform: FakePlatform, client: TestClient) -> None:
    caller = member("org_1", "mem_1")
    at_limit = post(client, platform, b'{"message":"' + b"x" * 280 + b'"}', caller=caller)
    assert at_limit.status_code == 200

    too_long = post(client, platform, b'{"message":"' + b"x" * 281 + b'"}', caller=caller)
    assert too_long.status_code == 422
    assert too_long.json() == {
        "error": "message_too_long",
        "message": "message must be 280 characters or fewer",
    }
    assert platform.header_usage(too_long.headers) is None

    for body in (b'{"message": 7}', b'["Hi"]', b'"Hi"', b'{"message":'):
        invalid = post(client, platform, body, caller=caller)
        assert invalid.status_code == 400, body
        assert invalid.json()["error"] == ErrorCode.INVALID_JSON, body
        assert platform.header_usage(invalid.headers) is None

    wrong_type = post(client, platform, b'{"message": 7}', caller=caller)
    assert "body.message" in wrong_type.json()["message"]
