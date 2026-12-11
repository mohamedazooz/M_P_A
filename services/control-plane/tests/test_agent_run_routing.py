from types import SimpleNamespace

import pytest
from httpx import ASGITransport, AsyncClient
from pydantic import SecretStr
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine
from sqlalchemy.pool import StaticPool

from mpa_control_plane import auth, main
from mpa_control_plane.database import get_db_session
from mpa_control_plane.models import Base


@pytest.mark.asyncio
async def test_run_requires_owner_selected_provider_and_model(monkeypatch) -> None:
    engine = create_async_engine(
        "sqlite+aiosqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    async with engine.begin() as connection:
        await connection.run_sync(Base.metadata.create_all)
    session_factory = async_sessionmaker(engine, expire_on_commit=False)

    async def override_db():
        async with session_factory() as session:
            yield session

    main.app.dependency_overrides[get_db_session] = override_db
    monkeypatch.setattr(
        auth,
        "get_settings",
        lambda: SimpleNamespace(api_token=SecretStr("run-mode-test-token")),
    )
    headers = {
        "Authorization": "Bearer run-mode-test-token",
        "Idempotency-Key": "run-mode-test-001",
    }
    try:
        async with AsyncClient(transport=ASGITransport(app=main.app), base_url="http://test") as client:
            response = await client.post(
                "/v1/hermes/runs",
                headers=headers,
                json={"input": "Hello", "mode": "chat"},
            )
            assert response.status_code == 409
            assert "Choose a provider and model" in response.json()["detail"]
    finally:
        main.app.dependency_overrides.pop(get_db_session, None)
        await engine.dispose()


@pytest.mark.asyncio
async def test_run_uses_selected_mode_agent_and_model(monkeypatch) -> None:
    engine = create_async_engine(
        "sqlite+aiosqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    async with engine.begin() as connection:
        await connection.run_sync(Base.metadata.create_all)
    session_factory = async_sessionmaker(engine, expire_on_commit=False)

    async def override_db():
        async with session_factory() as session:
            yield session

    main.app.dependency_overrides[get_db_session] = override_db
    monkeypatch.setattr(
        auth,
        "get_settings",
        lambda: SimpleNamespace(api_token=SecretStr("run-mode-test-token")),
    )
    monkeypatch.setattr(
        main,
        "get_settings",
        lambda: SimpleNamespace(
            openrouter_api_key=SecretStr("synthetic-openrouter-key"),
            gemini_api_key=SecretStr("synthetic-gemini-key"),
            groq_api_key=SecretStr("synthetic-groq-key"),
            hf_token=SecretStr("synthetic-hf-token"),
        ),
    )
    captured: dict[str, object] = {}

    class FakeHermesClient:
        def __init__(self, _settings):
            pass

        async def start_run(self, payload, *, idempotency_key, model_profile):
            captured["payload"] = payload
            captured["idempotency_key"] = idempotency_key
            captured["model_profile"] = model_profile
            return {"run_id": "run_selected_001", "status": "started"}

    monkeypatch.setattr(main, "HermesGatewayClient", FakeHermesClient)
    headers = {
        "Authorization": "Bearer run-mode-test-token",
        "Idempotency-Key": "run-mode-selected-001",
    }
    try:
        async with AsyncClient(transport=ASGITransport(app=main.app), base_url="http://test") as client:
            roles = await client.get("/v1/models/roles", headers=headers)
            assert roles.status_code == 200

            await client.put(
                "/v1/models/roles/planning",
                headers=headers,
                json={
                    "provider": "gemini",
                    "model": "gemini-2.5-pro",
                    "reasoning_effort": "high",
                },
            )
            await client.put(
                "/v1/agents/modes/plan_execute",
                headers=headers,
                json={"agent_id": "full_pipeline_orchestrator"},
            )

            response = await client.post(
                "/v1/hermes/runs",
                headers=headers,
                json={
                    "input": "Research and implement a project feature",
                    "mode": "plan_execute",
                    "project_slug": "sample-project",
                },
            )
            assert response.status_code == 200
            assert response.json()["run_id"] == "run_selected_001"
            assert response.json()["mpa_mode"] == "plan_execute"
            assert response.json()["agent"]["id"] == "full_pipeline_orchestrator"
            assert response.json()["selected_model"] == {
                "provider": "gemini",
                "model": "gemini-2.5-pro",
            }
            assert captured["model_profile"] == {
                "provider": "gemini",
                "model": "gemini-2.5-pro",
                "reasoning_effort": "high",
            }
            payload = captured["payload"]
            assert payload.mode == "plan_execute"
            assert "Do not stop after planning" in payload.instructions
    finally:
        main.app.dependency_overrides.pop(get_db_session, None)
        await engine.dispose()
