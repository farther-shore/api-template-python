from farthershore_backend.testing import FakePlatform, member, service
from starlette.testclient import TestClient

JSON = {"content-type": "application/json"}


def post(client: TestClient, platform: FakePlatform, body: bytes = b"", **sign):
    headers = platform.sign("POST", "/v1/example", body=body, **sign)
    return client.post(
        "/v1/example", content=body, headers={**headers, **JSON} if body else headers
    )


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
    assert platform.header_usage(response.headers) == {"example_units": {"example_units": 1}}


def test_the_body_is_optional(platform: FakePlatform, client: TestClient) -> None:
    response = post(client, platform, caller=member("org_1", "mem_1"))
    assert (response.status_code, response.json()["message"]) == (200, "Hello")


def test_unsigned_requests_are_refused(client: TestClient) -> None:
    response = client.post("/v1/example", json={"message": "Hi"})
    assert (response.status_code, response.json()) == (401, {"error": "missing_signature"})


def test_a_changed_body_is_refused(platform: FakePlatform, client: TestClient) -> None:
    headers = platform.sign(
        "POST", "/v1/example", body=b'{"message":"Hi"}', caller=member("org_1", "mem_1")
    )
    response = client.post("/v1/example", content=b'{"message":"Bye"}', headers={**headers, **JSON})
    assert (response.status_code, response.json()) == (401, {"error": "body_hash_mismatch"})


def test_a_caller_is_required(platform: FakePlatform, client: TestClient) -> None:
    response = post(client, platform)
    assert (response.status_code, response.json()) == (401, {"error": "principal_required"})
    assert platform.header_usage(response.headers) is None


def test_the_route_is_for_members_only(platform: FakePlatform, client: TestClient) -> None:
    response = post(client, platform, caller=service("org_1", "sa_1", "key_1"))
    assert (response.status_code, response.json()) == (403, {"error": "member_subject_required"})
    assert platform.header_usage(response.headers) is None


def test_framework_errors_use_the_same_shape(platform: FakePlatform, client: TestClient) -> None:
    caller = member("org_1", "mem_1")
    missing = client.get("/v1/nowhere", headers=platform.sign("GET", "/v1/nowhere", caller=caller))
    assert (missing.status_code, missing.json()) == (404, {"error": "not_found"})
    wrong = client.get("/v1/example", headers=platform.sign("GET", "/v1/example", caller=caller))
    assert (wrong.status_code, wrong.json()) == (405, {"error": "method_not_allowed"})


def test_an_unexpected_failure_is_answered_in_the_same_shape(
    platform: FakePlatform, monkeypatch
) -> None:
    from api.config import Settings
    from api.examples import service
    from api.main import create_app

    def broken(message: str) -> None:
        raise RuntimeError("database is down")

    monkeypatch.setattr(service, "greet", broken)
    app = create_app(Settings(FS_SECRET_KEY=platform.secret_key), platform.client())
    with TestClient(app, raise_server_exceptions=False) as client:
        response = post(client, platform, caller=member("org_1", "mem_1"))
    assert (response.status_code, response.json()) == (500, {"error": "internal_error"})
    assert platform.header_usage(response.headers) is None


def test_errors_share_one_shape(platform: FakePlatform, client: TestClient) -> None:
    caller = member("org_1", "mem_1")
    too_long = post(client, platform, b'{"message":"' + b"x" * 300 + b'"}', caller=caller)
    assert too_long.status_code == 422
    assert too_long.json()["error"] == "message_too_long"
    assert platform.header_usage(too_long.headers) is None

    invalid = post(client, platform, b'{"message": 7, "extra": true}', caller=caller)
    assert invalid.status_code == 422
    assert invalid.json()["error"] == "invalid_request"
    assert {item["field"] for item in invalid.json()["detail"]} == {"body.message", "body.extra"}
