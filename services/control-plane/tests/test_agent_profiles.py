from types import SimpleNamespace

import pytest
from httpx import ASGITransport, AsyncClient
from pydantic import SecretStr
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine
from sqlalchemy.pool import StaticPool

from mpa_control_plane import auth, main
from mpa_control_plane.database import get_db_session
from mpa_control_plane.models import Base, ModelRoleSetting


@pytest.mark.asyncio
async def test_agent_modes_are_independently_selectable_and_persisted(monkeypatch) -> None:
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

    app = main.app
    app.dependency_overrides[get_db_session] = override_db
    monkeypatch.setattr(
        auth,
        "get_settings",
        lambda: SimpleNamespace(api_token=SecretStr("agent-mode-test-token")),
    )
    headers = {"Authorization": "Bearer agent-mode-test-token"}

    try:
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            response = await client.get("/v1/agents/config", headers=headers)
            assert response.status_code == 200
            initial = response.json()
            assert initial["modes"]["chat"]["agent_id"] == "supervisor"
            assert initial["modes"]["plan_execute"]["agent_id"] == "full_pipeline_orchestrator"

            update_chat = await client.put(
                "/v1/agents/modes/chat",
                headers=headers,
                json={"agent_id": "research_specialist"},
            )
            assert update_chat.status_code == 200
            assert update_chat.json()["agent_id"] == "research_specialist"

            update_plan = await client.put(
                "/v1/agents/modes/plan_execute",
                headers=headers,
                json={"agent_id": "implementation_lead"},
            )
            assert update_plan.status_code == 200
            assert update_plan.json()["agent_id"] == "implementation_lead"

            refreshed = await client.get("/v1/agents/config", headers=headers)
            assert refreshed.status_code == 200
            assert refreshed.json()["modes"]["chat"]["agent_id"] == "research_specialist"
            assert refreshed.json()["modes"]["plan_execute"]["agent_id"] == "implementation_lead"
    finally:
        app.dependency_overrides.pop(get_db_session, None)
        await engine.dispose()


@pytest.mark.asyncio
async def test_agent_profile_instructions_are_editable(monkeypatch) -> None:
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

    app = main.app
    app.dependency_overrides[get_db_session] = override_db
    monkeypatch.setattr(
        auth,
        "get_settings",
        lambda: SimpleNamespace(api_token=SecretStr("agent-profile-test-token")),
    )
    headers = {"Authorization": "Bearer agent-profile-test-token"}

    try:
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            updated_prompt = "You are an independent researcher. Search official sources, verify claims, cite URLs and dates, and report evidence."
            response = await client.put(
                "/v1/agents/profiles/research_specialist",
                headers=headers,
                json={
                    "name": "Custom Research Lead",
                    "description": "Custom research profile.",
                    "instructions": updated_prompt,
                    "model_role": "inspection",
                },
            )
            assert response.status_code == 200
            assert response.json()["name"] == "Custom Research Lead"
            assert response.json()["instructions"] == updated_prompt
            assert response.json()["model_role"] == "inspection"

            config = await client.get("/v1/agents/config", headers=headers)
            profile = next(item for item in config.json()["profiles"] if item["id"] == "research_specialist")
            assert profile["instructions"] == updated_prompt
    finally:
        app.dependency_overrides.pop(get_db_session, None)
        await engine.dispose()



@pytest.mark.asyncio
async def test_assigned_agent_cannot_be_disabled_until_mode_is_reassigned(monkeypatch) -> None:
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

    app = main.app
    app.dependency_overrides[get_db_session] = override_db
    monkeypatch.setattr(
        auth,
        "get_settings",
        lambda: SimpleNamespace(api_token=SecretStr("agent-toggle-test-token")),
    )
    headers = {"Authorization": "Bearer agent-toggle-test-token"}

    try:
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            profile = await client.get("/v1/agents/config", headers=headers)
            assert profile.status_code == 200
            body = {
                "name": "M_P_A Supervisor",
                "description": "Interactive supervisor.",
                "instructions": "Coordinate user requests, tools, child agents and project execution safely.",
                "model_role": "chat",
                "enabled": False,
            }
            blocked = await client.put("/v1/agents/profiles/supervisor", headers=headers, json=body)
            assert blocked.status_code == 409
            reassign = await client.put(
                "/v1/agents/modes/chat",
                headers=headers,
                json={"agent_id": "research_specialist"},
            )
            assert reassign.status_code == 200
            disabled = await client.put("/v1/agents/profiles/supervisor", headers=headers, json=body)
            assert disabled.status_code == 200
            assert disabled.json()["enabled"] is False
    finally:
        app.dependency_overrides.pop(get_db_session, None)
        await engine.dispose()
