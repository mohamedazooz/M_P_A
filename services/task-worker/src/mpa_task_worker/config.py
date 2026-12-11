from functools import lru_cache
from pathlib import Path

from pydantic import Field, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="MPA_", extra="ignore")

    api_token: SecretStr = SecretStr("")
    control_plane_url: str = "http://control-plane:8080"
    dbos_system_database_url: SecretStr = SecretStr("")
    dbos_system_schema: str = "dbos"
    dbos_application_version: str = "0.3.0"
    worker_concurrency: int = Field(default=1, ge=1, le=2)
    projects_root: Path = Path("/workspace/projects")
    artifacts_root: Path = Path("/workspace/artifacts")
    openhands_agent_server_url: str = Field(
        default="http://openhands:8000", validation_alias="OPENHANDS_AGENT_SERVER_URL"
    )
    openhands_agent_server_key: SecretStr = Field(
        default=SecretStr(""), validation_alias="OPENHANDS_AGENT_SERVER_KEY"
    )
    openhands_llm_model: str = Field(
        default="openrouter/particle-ai/particle-1:free",
        validation_alias="OPENHANDS_LLM_MODEL",
    )
    openrouter_api_key: SecretStr = Field(default=SecretStr(""), validation_alias="OPENROUTER_API_KEY")
    gemini_api_key: SecretStr = Field(default=SecretStr(""), validation_alias="GEMINI_API_KEY")
    groq_api_key: SecretStr = Field(default=SecretStr(""), validation_alias="GROQ_API_KEY")
    kaggle_api_token: SecretStr = Field(default=SecretStr(""), validation_alias="KAGGLE_API_TOKEN")
    hf_token: SecretStr = Field(default=SecretStr(""), validation_alias="HF_TOKEN")
    openhands_llm_api_key: SecretStr = Field(
        default=SecretStr(""), validation_alias="OPENHANDS_LLM_API_KEY"
    )
    openhands_llm_base_url: str = Field(
        default="", validation_alias="OPENHANDS_LLM_BASE_URL"
    )
    # "docker" (default, ADR 0003) starts an isolated nested container per
    # task via the Docker socket mounted into the agent server. "local" runs
    # the conversation inside the agent-server container itself — dev-only
    # fallback with no per-task isolation.
    openhands_conversation_runtime: str = Field(
        default="docker", validation_alias="OPENHANDS_CONVERSATION_RUNTIME"
    )
    github_app_id: str = Field(default="", validation_alias="GITHUB_APP_ID")
    github_app_client_id: str = Field(default="", validation_alias="GITHUB_APP_CLIENT_ID")
    github_app_installation_id: str = Field(
        default="", validation_alias="GITHUB_APP_INSTALLATION_ID"
    )
    github_app_private_key: SecretStr = Field(
        default=SecretStr(""), validation_alias="GITHUB_APP_PRIVATE_KEY"
    )
    github_app_private_key_path: Path | None = Field(
        default=None, validation_alias="GITHUB_APP_PRIVATE_KEY_PATH"
    )
    poll_interval_seconds: float = Field(default=2.0, ge=1.0, le=10.0)
    test_command: str = ""
    test_timeout_seconds: int = Field(default=900, ge=30, le=7200)
    allow_unverified_pull_requests: bool = Field(default=False, validation_alias="MPA_ALLOW_UNVERIFIED_PULL_REQUESTS")
    telegram_bot_token: SecretStr = Field(
        default=SecretStr(""), validation_alias="TELEGRAM_BOT_TOKEN"
    )
    telegram_allowed_users: str = Field(default="", validation_alias="TELEGRAM_ALLOWED_USERS")
    telegram_home_channel: str = Field(default="", validation_alias="TELEGRAM_HOME_CHANNEL")
    telegram_dashboard_refresh_seconds: float = Field(default=30.0, ge=10.0, le=600.0)
    web_ui_url: str = Field(default="", validation_alias="MPA_WEB_UI_URL")


@lru_cache
def get_settings() -> Settings:
    return Settings()
