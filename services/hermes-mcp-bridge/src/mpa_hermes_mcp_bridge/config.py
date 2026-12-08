from functools import lru_cache

from pydantic import Field, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="MPA_", extra="ignore")

    api_token: SecretStr = SecretStr("")
    hermes_mcp_token: SecretStr = SecretStr("")
    control_plane_url: str = "http://control-plane:8080"
    task_worker_url: str = "http://task-worker:8091"
    rate_limit_per_minute: int = Field(default=240, ge=1, le=10_000)


@lru_cache
def get_settings() -> Settings:
    return Settings()
