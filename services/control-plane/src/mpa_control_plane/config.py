from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic import Field, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_prefix="MPA_",
        env_file=".env",
        extra="ignore",
    )

    api_token: SecretStr = SecretStr("")
    autonomy_mode: Literal["continuous", "ask_at_milestones", "ask_on_errors", "observe"] = Field(default="continuous", validation_alias="MPA_AUTONOMY_MODE")
    openrouter_api_key: SecretStr = Field(default=SecretStr(""), validation_alias="OPENROUTER_API_KEY")
    gemini_api_key: SecretStr = Field(default=SecretStr(""), validation_alias="GEMINI_API_KEY")
    hf_token: SecretStr = Field(default=SecretStr(""), validation_alias="HF_TOKEN")
    n8n_mcp_server_url: str = Field(default="", validation_alias="N8N_MCP_SERVER_URL")
    n8n_mcp_api_key: SecretStr = Field(default=SecretStr(""), validation_alias="N8N_MCP_API_KEY")
    kaggle_api_token: SecretStr = Field(default=SecretStr(""), validation_alias="KAGGLE_API_TOKEN")
    telegram_bot_token: SecretStr = Field(default=SecretStr(""), validation_alias="TELEGRAM_BOT_TOKEN")
    telegram_allowed_users: str = Field(default="", validation_alias="TELEGRAM_ALLOWED_USERS")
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
    mcp_bridge_url: str = Field(default="http://mcp-bridge:8092", validation_alias="MPA_MCP_BRIDGE_URL")
    openhands_agent_server_url: str = Field(default="http://openhands:8000", validation_alias="OPENHANDS_AGENT_SERVER_URL")
    artifacts_root: Path = Path("/workspace/artifacts")


@lru_cache
def get_settings() -> Settings:
    return Settings()
