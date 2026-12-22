from functools import lru_cache

from pydantic import Field, SecretStr, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    app_env: str = "development"
    database_url: str = "postgresql+asyncpg://infra:change-me@localhost:5432/infra"
    session_secret: SecretStr = Field(min_length=32)
    session_ttl_seconds: int = Field(default=28800, gt=0)
    cookie_secure: bool = False

    pve_url: str | None = None
    pve_token_id: str | None = None
    pve_token_secret: SecretStr | None = None
    pve_verify_tls: bool = True
    pve_timeout_seconds: int = Field(default=20, gt=0, le=120)

    matrix_homeserver: str | None = None
    matrix_access_token: SecretStr | None = None
    matrix_room_id: str | None = None

    @field_validator("session_secret")
    @classmethod
    def reject_example_secret(cls, value: SecretStr) -> SecretStr:
        if "replace" in value.get_secret_value().lower():
            raise ValueError("SESSION_SECRET must be replaced with a generated secret")
        return value


@lru_cache
def get_settings() -> Settings:
    return Settings()
