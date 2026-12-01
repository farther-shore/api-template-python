import json
import logging

import pytest
from pydantic import ValidationError

from api.config import Settings
from api.logs import JsonFormatter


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
    assert (settings.workers, settings.shutdown_timeout_seconds) == (1, 10)


def test_only_the_documented_variables_are_read(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("FS_SECRET_KEY", "fsrt_test_env")
    monkeypatch.setenv("WORKERS", "3")
    monkeypatch.setenv("port", "1234")
    settings = Settings()
    assert (settings.workers, settings.port) == (1, 3000)


@pytest.mark.parametrize(
    ("variable", "value"),
    [("FS_SECRET_KEY", "sk_live_wrong"), ("LOG_LEVEL", "verbose"), ("PORT", "0")],
)
def test_a_malformed_value_stops_the_service_and_names_the_variable(
    monkeypatch: pytest.MonkeyPatch, variable: str, value: str
) -> None:
    monkeypatch.setenv("FS_SECRET_KEY", "fsrt_test_env")
    monkeypatch.setenv(variable, value)
    with pytest.raises(ValidationError, match=variable) as caught:
        Settings()
    assert value not in str(caught.value)


def test_the_log_level_may_be_written_in_lower_case(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("FS_SECRET_KEY", "fsrt_test_env")
    monkeypatch.setenv("LOG_LEVEL", "debug")
    assert Settings().log_level == "DEBUG"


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
