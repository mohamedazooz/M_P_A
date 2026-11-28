from functools import lru_cache

from pydantic import Field, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_prefix="MPA_",
        env_file=".env",
        extra="ignore",
    )

    api_token: SecretStr = SecretStr("")
    openai_api_key: SecretStr = Field(default=SecretStr(""), validation_alias="OPENAI_API_KEY")
    realtime_model: str = Field(default="gpt-realtime-2.1", validation_alias="OPENAI_REALTIME_MODEL")
    realtime_client_secret_ttl_seconds: int = Field(default=600, ge=60, le=3600)
    hermes_api_server_url: str = Field(default="http://127.0.0.1:8642", validation_alias="HERMES_API_SERVER_URL")
    hermes_api_server_key: SecretStr = Field(default=SecretStr(""), validation_alias="HERMES_API_SERVER_KEY")
    session_secret: SecretStr = SecretStr("")
    owner_password_hash: SecretStr = SecretStr("")
    environment: str = "development"
    database_url: SecretStr = SecretStr("postgresql+asyncpg://mpa:change-me-locally@localhost:5432/mpa")
    task_dispatcher_url: str = "http://127.0.0.1:8091"


@lru_cache
def get_settings() -> Settings:
    return Settings()
