"""Settings, read from the environment. No other module reads the environment."""

from functools import lru_cache
from typing import Literal, Self

from pydantic import Field, ValidationError, field_validator, model_validator
from pydantic_core import ErrorDetails
from pydantic_settings import BaseSettings, SettingsConfigDict

_EVERY_INTERFACE = "0.0.0.0"
_LEVEL_ALIASES = {"WARN": "WARNING"}
# The most a stopping service keeps back, of its whole shutdown time, for
# usage that is still being delivered once requests have finished.
_USAGE_RESERVE_SECONDS = 2
# How a Farther Shore secret key starts. The SDK checks the rest.
_SECRET_KEY_PREFIXES = ("fsrt_live_", "fsrt_test_")
_SECRET_KEY_PROBLEM = f"FS_SECRET_KEY must start with {' or '.join(_SECRET_KEY_PREFIXES)}"
# What a missing key is answered with. The other templates say the same.
_KEY_NOT_SET = (
    "FS_SECRET_KEY is not set. Create a secret key with "
    "`farthershore backends keys create <business> --for all` and set it on this host "
    "(it is shown once; "
    "`farthershore docs read backend/connect` covers replacing a lost one)"
)
# What a backend named without its environment is answered with. The other
# templates say the same.
_BACKEND_WITHOUT_ENVIRONMENT = (
    "FS_BACKEND is set but FS_ENVIRONMENT is not. Set FS_ENVIRONMENT to production "
    "or to the name of a preview environment, or unset FS_BACKEND"
)
# What a variable must be, said when its value is of the wrong kind or out of
# range. The value itself is never repeated.
_MUST_BE = {
    "PORT": "PORT must be a whole number from 0 to 65535",
    "WEB_CONCURRENCY": "WEB_CONCURRENCY must be a whole number above 0",
    "LOG_LEVEL": "LOG_LEVEL must be debug, info, warn, error or critical",
    "SHUTDOWN_TIMEOUT_SECONDS": "SHUTDOWN_TIMEOUT_SECONDS must be a whole number above 0",
}


class Settings(BaseSettings):
    """Everything the service is configured with.

    A missing or malformed value stops the service at startup, with a message
    that names the variable.
    """

    model_config = SettingsConfigDict(
        extra="ignore", case_sensitive=True, hide_input_in_errors=True
    )

    # Required. The empty default only lets the validator below word the
    # problem of a key that is not set.
    fs_secret_key: str = Field(default="", alias="FS_SECRET_KEY", validate_default=True)
    # Which one backend and environment this deployment is. With neither, it
    # serves every environment the secret key does.
    fs_backend: str | None = Field(default=None, alias="FS_BACKEND")
    fs_environment: str | None = Field(default=None, alias="FS_ENVIRONMENT")
    fs_core_url: str | None = Field(default=None, alias="FS_CORE_URL")
    # The one interface to listen on, such as 127.0.0.1 behind a private
    # tunnel. Without it, every interface.
    host: str = Field(default=_EVERY_INTERFACE, alias="HOST")
    # 0 asks for any free port; the server logs the one it bound.
    port: int = Field(default=3000, alias="PORT", ge=0, le=65535)
    workers: int = Field(default=1, alias="WEB_CONCURRENCY", ge=1)
    log_level: Literal["DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"] = Field(
        default="INFO", alias="LOG_LEVEL"
    )
    # The whole time a stopping service has, from the stop signal to exit:
    # requests in flight finish first, then usage still being delivered.
    shutdown_timeout_seconds: int = Field(default=20, alias="SHUTDOWN_TIMEOUT_SECONDS", ge=1)
    # A container's hostname is its pod name, which tells replicas apart.
    hostname: str | None = Field(default=None, alias="HOSTNAME")

    @field_validator("fs_secret_key")
    @classmethod
    def _secret_key(cls, value: str) -> str:
        """Refuse a key that is not set or has the wrong prefix.

        An empty value, or one of only spaces, is not set. The message never
        repeats the key.
        """
        if not value.strip():
            raise ValueError(_KEY_NOT_SET)
        if not value.startswith(_SECRET_KEY_PREFIXES):
            raise ValueError(_SECRET_KEY_PROBLEM)
        return value

    @field_validator("log_level", mode="before")
    @classmethod
    def _upper(cls, value: object) -> object:
        if isinstance(value, str):
            return _LEVEL_ALIASES.get(value.upper(), value.upper())
        return value

    @field_validator("host", mode="before")
    @classmethod
    def _every_interface(cls, value: object) -> object:
        """Read an empty variable as one that is not set."""
        if value == "":
            return _EVERY_INTERFACE
        return value

    @field_validator("fs_backend", "fs_environment", mode="before")
    @classmethod
    def _unset(cls, value: object) -> object:
        """Read an empty variable as one that is not set."""
        if value == "":
            return None
        return value

    @model_validator(mode="after")
    def _exact_target(self) -> Self:
        if self.fs_backend is not None and self.fs_environment is None:
            raise ValueError(_BACKEND_WITHOUT_ENVIRONMENT)
        return self

    @property
    def usage_timeout_seconds(self) -> int:
        """The part of the shutdown time kept for usage still being delivered."""
        return max(1, min(_USAGE_RESERVE_SECONDS, self.shutdown_timeout_seconds // 2))

    @property
    def request_timeout_seconds(self) -> int:
        """The part of the shutdown time requests in flight get to finish."""
        return max(1, self.shutdown_timeout_seconds - self.usage_timeout_seconds)


def problems(error: ValidationError) -> list[str]:
    """Return one sentence for each problem with the settings.

    Each names its variable and never repeats the value, so a secret key is
    never written to a log.
    """
    return [_problem(detail) for detail in error.errors(include_url=False, include_input=False)]


def _problem(detail: ErrorDetails) -> str:
    # A problem one of the validators above worded is said as it is.
    raised = detail.get("ctx", {}).get("error")
    if isinstance(raised, ValueError):
        return str(raised)
    variable = ".".join(str(part) for part in detail["loc"])
    return _MUST_BE.get(variable, f"{variable} is not valid: {detail['msg']}")


@lru_cache
def get_settings() -> Settings:
    """Return the settings, read once."""
    return Settings()
