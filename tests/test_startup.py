"""What a deploy log shows when the service is started with bad settings."""

import os
import subprocess
import sys

import pytest
from pydantic import ValidationError

from api.config import Settings, problems

KEY_NOT_SET = (
    "FS_SECRET_KEY is not set. Create a secret key with "
    "`farthershore backends keys create <business> --for all` and set it on this host "
    "(it is shown once; "
    "`farthershore docs read backend/connect` covers replacing a lost one)"
)
WRONG_PREFIX = "FS_SECRET_KEY must start with fsrt_live_ or fsrt_test_"
# The same sentence in every template.
BACKEND_WITHOUT_ENVIRONMENT = (
    "FS_BACKEND is set but FS_ENVIRONMENT is not. Set FS_ENVIRONMENT to production "
    "or to the name of a preview environment, or unset FS_BACKEND"
)
PORT = "PORT must be a whole number from 0 to 65535"
WORKERS = "WEB_CONCURRENCY must be a whole number above 0"
LOG_LEVEL = "LOG_LEVEL must be debug, info, warn, error or critical"
SHUTDOWN = "SHUTDOWN_TIMEOUT_SECONDS must be a whole number above 0"
GOOD_KEY = {"FS_SECRET_KEY": "fsrt_test_env"}
# Every variable the service reads: none of the caller's reaches the process.
READ = (
    "FS_SECRET_KEY",
    "FS_BACKEND",
    "FS_ENVIRONMENT",
    "FS_CORE_URL",
    "HOST",
    "PORT",
    "WEB_CONCURRENCY",
    "LOG_LEVEL",
    "SHUTDOWN_TIMEOUT_SECONDS",
)


def start(settings: dict[str, str]) -> subprocess.CompletedProcess[str]:
    """Run the entry point, ``python -m api``, with only these settings."""
    inherited = {name: value for name, value in os.environ.items() if name not in READ}
    return subprocess.run(
        [sys.executable, "-m", "api"],
        env={**inherited, **settings},
        capture_output=True,
        text=True,
        check=False,
        timeout=60,
    )


@pytest.mark.parametrize(
    ("settings", "lines"),
    [
        ({}, [KEY_NOT_SET]),
        ({"FS_SECRET_KEY": ""}, [KEY_NOT_SET]),
        ({"FS_SECRET_KEY": " \t"}, [KEY_NOT_SET]),
        ({"FS_SECRET_KEY": "sk_live_wrong"}, [WRONG_PREFIX]),
        ({**GOOD_KEY, "PORT": "eighty"}, [PORT]),
        ({**GOOD_KEY, "PORT": "70000"}, [PORT]),
        ({**GOOD_KEY, "PORT": "-1"}, [PORT]),
        ({**GOOD_KEY, "WEB_CONCURRENCY": "0"}, [WORKERS]),
        ({**GOOD_KEY, "WEB_CONCURRENCY": "many"}, [WORKERS]),
        ({**GOOD_KEY, "LOG_LEVEL": "verbose"}, [LOG_LEVEL]),
        ({**GOOD_KEY, "SHUTDOWN_TIMEOUT_SECONDS": "0"}, [SHUTDOWN]),
        ({**GOOD_KEY, "SHUTDOWN_TIMEOUT_SECONDS": "20s"}, [SHUTDOWN]),
        ({**GOOD_KEY, "FS_BACKEND": "backend"}, [BACKEND_WITHOUT_ENVIRONMENT]),
        (
            {**GOOD_KEY, "FS_BACKEND": "backend", "FS_ENVIRONMENT": ""},
            [BACKEND_WITHOUT_ENVIRONMENT],
        ),
        # Every problem at once, each on its own line.
        (
            {
                "FS_SECRET_KEY": "sk_live_wrong",
                "PORT": "eighty",
                "WEB_CONCURRENCY": "0",
                "LOG_LEVEL": "verbose",
                "SHUTDOWN_TIMEOUT_SECONDS": "0",
            },
            [WRONG_PREFIX, PORT, WORKERS, LOG_LEVEL, SHUTDOWN],
        ),
        # An option only the SDK refuses is reported the same way.
        (
            {**GOOD_KEY, "FS_BACKEND": "backend", "FS_ENVIRONMENT": "*"},
            ["a preview needs its own name, slug or id, not a wildcard or production"],
        ),
    ],
)
def test_bad_settings_stop_the_service_with_one_line_for_each_problem(
    settings: dict[str, str], lines: list[str]
) -> None:
    stopped = start(settings)
    # Nothing else: no traceback, no error type, no link, and never a value.
    expected = [f"api: {line}\n" for line in lines]
    assert stopped.stderr == "".join(expected)
    assert stopped.stdout == ""
    assert stopped.returncode == 1


def test_a_secret_key_is_never_written_to_the_log() -> None:
    stopped = start({"FS_SECRET_KEY": "sk_live_very_secret", "PORT": "eighty"})
    assert "very_secret" not in stopped.stderr + stopped.stdout
    assert stopped.returncode == 1


def test_a_backend_without_an_environment_is_named_in_one_sentence(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("FS_SECRET_KEY", "fsrt_test_env")
    monkeypatch.setenv("FS_BACKEND", "backend")
    monkeypatch.delenv("FS_ENVIRONMENT", raising=False)
    with pytest.raises(ValidationError) as caught:
        Settings()
    assert problems(caught.value) == [BACKEND_WITHOUT_ENVIRONMENT]


def test_a_problem_never_repeats_the_value(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("FS_SECRET_KEY", "sk_live_very_secret")
    monkeypatch.setenv("PORT", "eighty")
    monkeypatch.setenv("LOG_LEVEL", "verbose")
    with pytest.raises(ValidationError) as caught:
        Settings()
    found = problems(caught.value)
    assert found == [WRONG_PREFIX, PORT, LOG_LEVEL]
    for value in ("very_secret", "eighty", "verbose"):
        assert value not in "".join(found)
