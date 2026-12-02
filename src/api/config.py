"""Settings, read from the environment. No other module reads the environment."""

from functools import lru_cache
from typing import Literal

from pydantic import Field, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Everything the service is configured with.

    A missing or malformed value stops the service at startup, with a message
    that names the variable.
    """

    model_config = SettingsConfigDict(
        extra="ignore", case_sensitive=True, hide_input_in_errors=True
    )

    fs_secret_key: str = Field(alias="FS_SECRET_KEY", pattern=r"^fsrt_(live|test)_.+")
    fs_core_url: str | None = Field(default=None, alias="FS_CORE_URL")
    port: int = Field(default=3000, alias="PORT", ge=1, le=65535)
    workers: int = Field(default=1, alias="WEB_CONCURRENCY", ge=1)
    log_level: Literal["DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"] = Field(
        default="INFO", alias="LOG_LEVEL"
    )
    # How long a stopping service waits for requests in flight. Usage still
    # being delivered gets ten more seconds after that.
    shutdown_timeout_seconds: int = Field(default=10, alias="SHUTDOWN_TIMEOUT_SECONDS", ge=1)
    # A container's hostname is its pod name, which tells replicas apart.
    hostname: str | None = Field(default=None, alias="HOSTNAME")

    @field_validator("log_level", mode="before")
    @classmethod
    def _upper(cls, value: object) -> object:
        if isinstance(value, str):
            return value.upper()
        return value


@lru_cache
def get_settings() -> Settings:
    """Return the settings, read once."""
    return Settings()
