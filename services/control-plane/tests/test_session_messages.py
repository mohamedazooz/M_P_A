import pytest
from httpx import ASGITransport, AsyncClient
from pydantic import SecretStr
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine
from sqlalchemy.pool import StaticPool
from types import SimpleNamespace

from mpa_control_plane import auth, main
from mpa_control_plane.database import get_db_session
from mpa_control_plane.main import app
from mpa_control_plane.models import Base


async def _setup(monkeypatch):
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

    app.dependency_overrides[get_db_session] = override_db
    monkeypatch.setattr(
        auth,
        "get_settings",
        lambda: SimpleNamespace(api_token=SecretStr("session-msg-token")),
    )
    return engine


@pytest.mark.asyncio
async def test_session_messages_roundtrip_is_ordered_and_idempotent(monkeypatch) -> None:
    engine = await _setup(monkeypatch)
    headers = {"Authorization": "Bearer session-msg-token"}
    try:
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            created = await client.post(
                "/v1/sessions",
                headers=headers,
                json={"title": "Design review", "project_slug": "sample-project"},
            )
            assert created.status_code == 201
            session_id = created.json()["id"]
            assert created.json()["project_slug"] == "sample-project"

            user_message = await client.post(
                "/v1/sessions/" + session_id + "/messages",
                headers=headers,
                json={"role": "user", "content": "Check the health endpoint.", "run_id": "run_001"},
            )
            assert user_message.status_code == 201

            assistant_message = await client.post(
                "/v1/sessions/" + session_id + "/messages",
                headers=headers,
                json={"role": "assistant", "content": "Health endpoint verified.", "run_id": "run_001"},
            )
            assert assistant_message.status_code == 201

            duplicate = await client.post(
                "/v1/sessions/" + session_id + "/messages",
                headers=headers,
                json={"role": "user", "content": "Check the health endpoint.", "run_id": "run_001"},
            )
            assert duplicate.status_code == 201
            assert duplicate.json()["id"] == user_message.json()["id"]

            listed = await client.get("/v1/sessions/" + session_id + "/messages", headers=headers)
            assert listed.status_code == 200
            messages = listed.json()
            assert [item["role"] for item in messages] == ["user", "assistant"]
            assert messages[0]["content"] == "Check the health endpoint."

            missing = await client.get(
                "/v1/sessions/00000000-0000-4000-8000-000000000009/messages",
                headers=headers,
            )
            assert missing.status_code == 404
    finally:
        app.dependency_overrides.pop(get_db_session, None)
        await engine.dispose()


@pytest.mark.asyncio
async def test_hermes_run_persists_user_message_for_backend_session(monkeypatch) -> None:
    engine = await _setup(monkeypatch)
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

    class FakeHermesClient:
        def __init__(self, _settings):
            pass

        async def start_run(self, payload, *, idempotency_key, model_profile):
            return {"run_id": "run_persist_001", "status": "started"}

    monkeypatch.setattr(main, "HermesGatewayClient", FakeHermesClient)
    headers = {"Authorization": "Bearer session-msg-token"}
    try:
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            roles = await client.get("/v1/models/roles", headers=headers)
            assert roles.status_code == 200
            configured = await client.put(
                "/v1/models/roles/chat",
                headers=headers,
                json={"provider": "openrouter", "model": "example/chat-model", "reasoning_effort": "medium"},
            )
            assert configured.status_code == 200

            created = await client.post(
                "/v1/sessions",
                headers=headers,
                json={"title": "Backend chat"},
            )
            session_id = created.json()["id"]

            run = await client.post(
                "/v1/hermes/runs",
                headers={**headers, "Idempotency-Key": "persist-run-001"},
                json={"input": "Summarize the project board.", "mode": "chat", "session_id": session_id},
            )
            assert run.status_code == 200

            listed = await client.get("/v1/sessions/" + session_id + "/messages", headers=headers)
            messages = listed.json()
            assert len(messages) == 1
            assert messages[0]["role"] == "user"
            assert messages[0]["content"] == "Summarize the project board."
            assert messages[0]["run_id"] == "run_persist_001"

            unknown_session_run = await client.post(
                "/v1/hermes/runs",
                headers={**headers, "Idempotency-Key": "persist-run-002"},
                json={
                    "input": "Local-only session message.",
                    "mode": "chat",
                    "session_id": "not-a-uuid",
                },
            )
            assert unknown_session_run.status_code == 200
    finally:
        app.dependency_overrides.pop(get_db_session, None)
        await engine.dispose()
