import asyncio
from pathlib import Path
from types import SimpleNamespace

from pydantic import SecretStr

import mpa_task_worker.activities as activities


def test_openhands_conversation_uses_bounded_openrouter_retries(monkeypatch) -> None:
    settings = SimpleNamespace(
        openhands_agent_server_key=SecretStr("synthetic-server-key"),
        openhands_agent_server_url="http://localhost:8000",
        openhands_llm_api_key=SecretStr("synthetic-test-key"),
        openrouter_api_key=SecretStr("synthetic-test-key"),
        gemini_api_key=SecretStr("synthetic-gemini-key"),
        openhands_llm_model="openrouter/particle-ai/particle-1:free",
        openhands_llm_base_url="",
        openhands_conversation_runtime="local",
    )
    monkeypatch.setattr(activities, "get_settings", lambda: settings)
    captured: dict = {}

    async def fake_request(method: str, path: str, **kwargs):
        captured.update(kwargs["json"])
        return {"id": "conversation-test"}

    client = activities.OpenHandsClient()
    monkeypatch.setattr(client, "request", fake_request)
    conversation_id = asyncio.run(
        client.start_conversation(
            {
                "task_id": "12345678-1234-1234-1234-123456789012",
                "project_slug": "test-project",
                "prompt": "Run a tiny deterministic test.",
                "llm_provider": "openrouter",
                "llm_model": "particle-ai/particle-1:free",
            },
            Path("/workspace"),
            "a" * 40,
        )
    )

    assert conversation_id == "conversation-test"
    llm = captured["agent_settings"]["llm"]
    assert llm["model"] == "openrouter/particle-ai/particle-1:free"
    assert llm["num_retries"] == 5
    assert llm["retry_min_wait"] == 8
    assert llm["retry_max_wait"] == 64


def test_openhands_uses_huggingface_openai_compatible_endpoint(monkeypatch) -> None:
    settings = SimpleNamespace(
        openhands_agent_server_key=SecretStr("synthetic-server-key"),
        openhands_agent_server_url="http://localhost:8000",
        hf_token=SecretStr("synthetic-hf-token"),
        openhands_llm_base_url="",
        openhands_conversation_runtime="local",
    )
    monkeypatch.setattr(activities, "get_settings", lambda: settings)
    captured: dict = {}

    async def fake_request(method: str, path: str, **kwargs):
        captured.update(kwargs["json"])
        return {"id": "hf-conversation-test"}

    client = activities.OpenHandsClient()
    monkeypatch.setattr(client, "request", fake_request)
    conversation_id = asyncio.run(
        client.start_conversation(
            {
                "task_id": "12345678-1234-1234-1234-123456789012",
                "project_slug": "test-project",
                "prompt": "Use the selected Hugging Face model.",
                "llm_provider": "huggingface",
                "llm_model": "Qwen/Qwen3-4B-Instruct-2507",
            },
            Path("/workspace"),
            "b" * 40,
        )
    )

    assert conversation_id == "hf-conversation-test"
    llm = captured["agent_settings"]["llm"]
    assert llm["model"] == "openai/Qwen/Qwen3-4B-Instruct-2507"
    assert llm["api_key"] == "synthetic-hf-token"
    assert llm["base_url"] == "https://router.huggingface.co/v1"


def test_openhands_invalid_runtime_falls_back_to_docker(monkeypatch) -> None:
    settings = SimpleNamespace(
        openhands_agent_server_key=SecretStr("synthetic-server-key"),
        openhands_agent_server_url="http://localhost:8000",
        openhands_llm_api_key=SecretStr("synthetic-test-key"),
        openrouter_api_key=SecretStr("synthetic-test-key"),
        gemini_api_key=SecretStr("synthetic-gemini-key"),
        openhands_llm_model="openrouter/particle-ai/particle-1:free",
        openhands_llm_base_url="",
        openhands_conversation_runtime="bogus",
    )
    monkeypatch.setattr(activities, "get_settings", lambda: settings)
    captured: dict = {}

    async def fake_request(method: str, path: str, **kwargs):
        captured.update(kwargs["json"])
        return {"id": "docker-conversation-test"}

    client = activities.OpenHandsClient()
    monkeypatch.setattr(client, "request", fake_request)
    conversation_id = asyncio.run(
        client.start_conversation(
            {
                "task_id": "12345678-1234-1234-1234-123456789012",
                "project_slug": "test-project",
                "prompt": "Run a tiny deterministic test.",
                "llm_provider": "openrouter",
                "llm_model": "particle-ai/particle-1:free",
            },
            Path("/workspace"),
            "c" * 40,
        )
    )

    assert conversation_id == "docker-conversation-test"
    assert captured["conversation_runtime"] == "docker"
