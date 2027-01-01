import json
import logging

import pytest
from farthershore_backend import ConfigurationError
from pydantic import ValidationError

from api.config import Settings
from api.logs import JsonFormatter, ProbeFilter, configure_logging
from api.main import _client


def test_settings_come_from_the_environment(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("FS_SECRET_KEY", "fsrt_test_env")
    monkeypatch.setenv("PORT", "8080")
    monkeypatch.setenv("HOSTNAME", "pod-7")
    settings = Settings()
    assert (settings.fs_secret_key, settings.port, settings.hostname) == (
        "fsrt_test_env",
        8080,
        "pod-7",
    )
    assert (settings.workers, settings.shutdown_timeout_seconds) == (1, 20)


def test_one_shutdown_time_is_split_between_requests_and_usage() -> None:
    def split(total: int) -> tuple[int, int]:
        settings = Settings(FS_SECRET_KEY="fsrt_test_x", SHUTDOWN_TIMEOUT_SECONDS=total)
        return (settings.request_timeout_seconds, settings.usage_timeout_seconds)

    # Requests in flight finish first; the rest is kept for their usage.
    assert Settings(FS_SECRET_KEY="fsrt_test_x").shutdown_timeout_seconds == 20
    # The last two seconds, the same as the other templates.
    assert split(20) == (18, 2)
    assert split(60) == (58, 2)
    assert split(6) == (4, 2)
    assert split(4) == (2, 2)
    assert split(3) == (2, 1)
    assert split(2) == (1, 1)
    assert split(1) == (1, 1)


def test_the_service_listens_on_every_interface_unless_told_one(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("FS_SECRET_KEY", "fsrt_test_env")
    monkeypatch.delenv("HOST", raising=False)
    assert Settings().host == "0.0.0.0"
    monkeypatch.setenv("HOST", "")
    assert Settings().host == "0.0.0.0"
    monkeypatch.setenv("HOST", "127.0.0.1")
    assert Settings().host == "127.0.0.1"


def test_the_port_may_be_zero_for_any_free_port(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("FS_SECRET_KEY", "fsrt_test_env")
    for port in ("0", "1", "65535"):
        monkeypatch.setenv("PORT", port)
        assert Settings().port == int(port)


def test_only_the_documented_variables_are_read(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("FS_SECRET_KEY", "fsrt_test_env")
    monkeypatch.setenv("WORKERS", "3")
    monkeypatch.setenv("port", "1234")
    settings = Settings()
    assert (settings.workers, settings.port) == (1, 3000)


@pytest.mark.parametrize(
    ("variable", "value"),
    [
        ("FS_SECRET_KEY", "sk_live_wrong"),
        ("LOG_LEVEL", "verbose"),
        ("PORT", "70000"),
        ("PORT", "-1"),
        # Not "http": the validation error links to a page, whose address has it.
        ("PORT", "eighty"),
        ("SHUTDOWN_TIMEOUT_SECONDS", "0"),
        ("SHUTDOWN_TIMEOUT_SECONDS", "20s"),
    ],
)
def test_a_malformed_value_stops_the_service_and_names_the_variable(
    monkeypatch: pytest.MonkeyPatch, variable: str, value: str
) -> None:
    monkeypatch.setenv("FS_SECRET_KEY", "fsrt_test_env")
    monkeypatch.setenv(variable, value)
    with pytest.raises(ValidationError, match=variable) as caught:
        Settings()
    assert value not in str(caught.value)


@pytest.mark.parametrize("key", ["sk_live_wrong", "fsrt_wrong", "fsrt_live-x", " fsrt_live_x"])
def test_a_secret_key_with_the_wrong_prefix_is_named_beside_every_other_problem(
    monkeypatch: pytest.MonkeyPatch, key: str
) -> None:
    monkeypatch.setenv("FS_SECRET_KEY", key)
    monkeypatch.setenv("PORT", "http")
    with pytest.raises(ValidationError) as caught:
        Settings()
    problems = str(caught.value)
    assert "FS_SECRET_KEY must start with fsrt_live_ or fsrt_test_" in problems
    assert "PORT" in problems
    assert caught.value.error_count() == 2
    # The message never repeats the key.
    assert key not in problems


@pytest.mark.parametrize("key", ["fsrt_live_x", "fsrt_test_x"])
def test_a_secret_key_of_either_kind_is_accepted(monkeypatch: pytest.MonkeyPatch, key: str) -> None:
    monkeypatch.setenv("FS_SECRET_KEY", key)
    assert Settings().fs_secret_key == key


@pytest.mark.parametrize("environment", [None, ""])
def test_a_backend_without_an_environment_stops_the_service(
    monkeypatch: pytest.MonkeyPatch, environment: str | None
) -> None:
    monkeypatch.setenv("FS_SECRET_KEY", "fsrt_test_env")
    monkeypatch.setenv("FS_BACKEND", "backend")
    monkeypatch.delenv("FS_ENVIRONMENT", raising=False)
    if environment is not None:
        monkeypatch.setenv("FS_ENVIRONMENT", environment)
    with pytest.raises(ValidationError, match="FS_ENVIRONMENT"):
        Settings()


def test_the_client_is_for_the_configured_backend_and_environment(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("FS_SECRET_KEY", "fsrt_test_env")
    for backend, environment in (("", ""), ("", "production"), ("backend", "pr-42")):
        monkeypatch.setenv("FS_BACKEND", backend)
        monkeypatch.setenv("FS_ENVIRONMENT", environment)
        settings = Settings()
        assert settings.fs_backend == (backend or None)
        assert settings.fs_environment == (environment or None)
        given: dict[str, object] = {}
        monkeypatch.setattr(
            "api.main.Client", lambda _given=given, **options: _given.update(options)
        )
        _client(settings)
        assert (given["backend"], given["environment"]) == (backend or None, environment or None)


def test_a_wildcard_environment_stops_the_service() -> None:
    settings = Settings(FS_SECRET_KEY="fsrt_test_x", FS_BACKEND="backend", FS_ENVIRONMENT="*")
    with pytest.raises(ConfigurationError):
        _client(settings)


def test_the_log_level_may_be_written_in_lower_case(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("FS_SECRET_KEY", "fsrt_test_env")
    monkeypatch.setenv("LOG_LEVEL", "debug")
    assert Settings().log_level == "DEBUG"
    # "warn" is how the other templates spell it.
    monkeypatch.setenv("LOG_LEVEL", "warn")
    assert Settings().log_level == "WARNING"


def test_each_worker_process_is_named_apart() -> None:
    import os

    from api.main import _instance_id

    one = Settings(FS_SECRET_KEY="fsrt_test_x", HOSTNAME="pod-7")
    many = Settings(FS_SECRET_KEY="fsrt_test_x", HOSTNAME="host", WEB_CONCURRENCY=4)
    assert _instance_id(one) == "pod-7"
    assert _instance_id(many) == f"host-{os.getpid()}"
    assert _instance_id(Settings(FS_SECRET_KEY="fsrt_test_x")) is None


def test_a_missing_secret_key_stops_the_service(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("FS_SECRET_KEY", raising=False)
    with pytest.raises(ValidationError, match="FS_SECRET_KEY"):
        Settings()


@pytest.mark.parametrize("value", [None, "", " \t\n"])
def test_a_secret_key_that_is_missing_empty_or_blank_is_not_set(
    monkeypatch: pytest.MonkeyPatch, value: str | None
) -> None:
    monkeypatch.delenv("FS_SECRET_KEY", raising=False)
    if value is not None:
        monkeypatch.setenv("FS_SECRET_KEY", value)
    with pytest.raises(ValidationError) as caught:
        Settings()
    assert caught.value.error_count() == 1
    # The same sentence in every template.
    assert caught.value.errors()[0]["msg"] == (
        "Value error, FS_SECRET_KEY is not set. Create a secret key with "
        "`farthershore backends keys create <business> --for all` and set it on this host "
        "(it is shown once; "
        "`farthershore docs read backend/connect` covers replacing a lost one)"
    )


def test_logs_are_one_json_object_per_line() -> None:
    record = logging.LogRecord("api", logging.WARNING, __file__, 1, "slow %s", ("request",), None)
    record.request_id = "req_1"
    entry = json.loads(JsonFormatter().format(record))
    assert entry["level"] == "warning"
    assert (entry["logger"], entry["message"], entry["request_id"]) == (
        "api",
        "slow request",
        "req_1",
    )
    assert "\n" not in JsonFormatter().format(record)


def _access(method: str, path: str, status: int) -> logging.LogRecord:
    """A record as the server writes it to its access log."""
    return logging.LogRecord(
        "uvicorn.access",
        logging.INFO,
        __file__,
        1,
        '%s - "%s %s HTTP/%s" %d',
        ("127.0.0.1:5000", method, path, "1.1", status),
        None,
    )


@pytest.mark.parametrize(
    ("method", "path", "logged"),
    [
        ("GET", "/healthz", False),
        ("GET", "/readyz", False),
        ("HEAD", "/healthz", False),
        ("GET", "/readyz?verbose=1", False),
        ("POST", "/v1/example", True),
        ("GET", "/v1/healthz", True),
        ("GET", "/healthz/more", True),
        # Not a probe: it is refused like any other unsigned request.
        ("POST", "/healthz", True),
    ],
)
def test_the_probes_stay_out_of_the_request_log(method: str, path: str, logged: bool) -> None:
    assert ProbeFilter().filter(_access(method, path, 200)) is logged


def test_only_access_records_are_judged_as_probes() -> None:
    record = logging.LogRecord("api", logging.INFO, __file__, 1, "GET /healthz", (), None)
    assert ProbeFilter().filter(record) is True


def test_the_probe_filter_is_on_the_servers_access_log_once() -> None:
    access = logging.getLogger("uvicorn.access")
    root = logging.getLogger()
    before = (list(access.filters), list(root.handlers), root.level)
    try:
        configure_logging("INFO")
        configure_logging("INFO")
        assert [type(item) for item in access.filters] == [ProbeFilter]
        assert access.isEnabledFor(logging.INFO)
        assert access.filter(_access("GET", "/healthz", 200)) is False
        assert access.filter(_access("POST", "/v1/example", 200)) is not False
    finally:
        access.filters[:] = before[0]
        root.handlers[:] = before[1]
        root.setLevel(before[2])


def test_a_log_line_survives_awkward_extras() -> None:
    record = logging.LogRecord("api", logging.INFO, __file__, 1, "hello", (), None)
    record.level = "forged"
    record.time = "forged"
    record.odd = {("a", "b"): object()}
    record.stack_info = "Stack (most recent call last):\n  here"
    line = JsonFormatter().format(record)
    entry = json.loads(line)
    assert "\n" not in line
    assert (entry["level"], entry["message"]) == ("info", "hello")
    assert entry["time"] != "forged"
    assert "here" in entry["stack"]
