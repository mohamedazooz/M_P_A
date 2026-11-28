from functools import lru_cache
from pathlib import Path

from pydantic import Field, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="MPA_", extra="ignore")

    api_token: SecretStr = SecretStr("")
    control_plane_url: str = "http://control-plane:8080"
    temporal_address: str = "temporal:7233"
    temporal_namespace: str = "default"
    temporal_api_key: SecretStr = SecretStr("")
    temporal_task_queue: str = "mpa-agent-tasks"
    projects_root: Path = Path("/workspace/projects")
    artifacts_root: Path = Path("/workspace/artifacts")
    openhands_agent_server_url: str = Field(
        default="http://openhands:8000",
        validation_alias="OPENHANDS_AGENT_SERVER_URL",
    )
    openhands_agent_server_key: SecretStr = Field(
        default=SecretStr(""),
        validation_alias="OPENHANDS_AGENT_SERVER_KEY",
    )
    openhands_llm_model: str = Field(
        default="openai/gpt-5.5",
        validation_alias="OPENHANDS_LLM_MODEL",
    )
    openhands_llm_api_key: SecretStr = Field(
        default=SecretStr(""),
        validation_alias="OPENHANDS_LLM_API_KEY",
    )
    openhands_llm_base_url: str = Field(
        default="",
        validation_alias="OPENHANDS_LLM_BASE_URL",
    )
    poll_interval_seconds: float = Field(default=2.0, ge=1.0, le=10.0)


@lru_cache
def get_settings() -> Settings:
    return Settings()
