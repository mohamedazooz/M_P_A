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
    groq_api_key: SecretStr = Field(default=SecretStr(""), validation_alias="GROQ_API_KEY")
    hf_token: SecretStr = Field(default=SecretStr(""), validation_alias="HF_TOKEN")
    n8n_mcp_server_url: str = Field(default="", validation_alias="N8N_MCP_SERVER_URL")
    n8n_mcp_api_key: SecretStr = Field(default=SecretStr(""), validation_alias="N8N_MCP_API_KEY")
    kaggle_api_token: SecretStr = Field(default=SecretStr(""), validation_alias="KAGGLE_API_TOKEN")
    telegram_bot_token: SecretStr = Field(default=SecretStr(""), validation_alias="TELEGRAM_BOT_TOKEN")
    telegram_allowed_users: str = Field(default="", validation_alias="TELEGRAM_ALLOWED_USERS")
    telegram_home_channel: str = Field(default="", validation_alias="TELEGRAM_HOME_CHANNEL")
    openai_api_key: SecretStr = Field(default=SecretStr(""), validation_alias="OPENAI_API_KEY")
    elevenlabs_api_key: SecretStr = Field(default=SecretStr(""), validation_alias="ELEVENLABS_API_KEY")
    elevenlabs_agent_id: str = Field(default="", validation_alias="ELEVENLABS_AGENT_ID")
    langsmith_api_key: SecretStr = Field(default=SecretStr(""), validation_alias="LANGSMITH_API_KEY")
    langsmith_endpoint: str = Field(default="https://api.smith.langchain.com", validation_alias="LANGSMITH_ENDPOINT")
    langsmith_project: str = Field(default="mpa", validation_alias="LANGSMITH_PROJECT")
    tracing_enabled: bool = Field(default=False, validation_alias="MPA_TRACING_ENABLED")
    tracing_sample_rate: float = Field(default=0.05, ge=0.0, le=1.0, validation_alias="MPA_TRACING_SAMPLE_RATE")
    realtime_model: str = Field(default="gemini-2.0-flash-exp", validation_alias="GEMINI_REALTIME_MODEL")
    realtime_client_secret_ttl_seconds: int = Field(default=600, ge=60, le=3600)
    hermes_api_server_url: str = Field(default="http://127.0.0.1:8642", validation_alias="HERMES_API_SERVER_URL")
    hermes_api_server_key: SecretStr = Field(default=SecretStr(""), validation_alias="HERMES_API_SERVER_KEY")
    session_secret: SecretStr = SecretStr("")
    owner_password_hash: SecretStr = SecretStr("")
    environment: str = "development"
    database_url: SecretStr = SecretStr("postgresql+asyncpg://mpa:change-me-locally@localhost:5432/mpa")
    database_pool_size: int = Field(default=5, ge=1, le=20)
    database_max_overflow: int = Field(default=5, ge=0, le=20)
    database_pool_timeout_seconds: float = Field(default=30.0, ge=1.0, le=120.0)
    database_pool_recycle_seconds: int = Field(default=1800, ge=60, le=86400)
    task_dispatcher_url: str = "http://127.0.0.1:8091"
    mcp_bridge_url: str = Field(default="http://mcp-bridge:8092", validation_alias="MPA_MCP_BRIDGE_URL")
    voice_service_url: str = Field(default="http://voice:8093", validation_alias="MPA_VOICE_SERVICE_URL")
    openhands_agent_server_url: str = Field(default="http://openhands:8000", validation_alias="OPENHANDS_AGENT_SERVER_URL")
    artifacts_root: Path = Path("/workspace/artifacts")
    env_file: Path = Field(default=Path("/workspace/.env"), validation_alias="MPA_ENV_FILE")


@lru_cache
def get_settings() -> Settings:
    return Settings()
