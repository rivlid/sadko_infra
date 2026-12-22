from functools import lru_cache

from pydantic import SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    app_env: str = "development"
    database_url: str = "postgresql+asyncpg://infra:change-me@localhost:5432/infra"

    pve_url: str | None = None
    pve_token_id: str | None = None
    pve_token_secret: SecretStr | None = None
    pve_verify_tls: bool = True

    matrix_homeserver: str | None = None
    matrix_access_token: SecretStr | None = None
    matrix_room_id: str | None = None


@lru_cache
def get_settings() -> Settings:
    return Settings()
