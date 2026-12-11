from types import SimpleNamespace

import pytest
from httpx import ASGITransport, AsyncClient
from pydantic import SecretStr
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine
from sqlalchemy.pool import StaticPool

from mpa_control_plane.database import get_db_session
from mpa_control_plane.main import app
from mpa_control_plane.models import Base


@pytest.mark.asyncio
async def test_model_role_routes_load_and_persist_independent_settings() -> None:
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
    from mpa_control_plane import auth
    auth_settings = SimpleNamespace(api_token=SecretStr("model-route-test-token"))
    monkeypatch = pytest.MonkeyPatch()
    monkeypatch.setattr(auth, "get_settings", lambda: auth_settings)
    headers = {"Authorization": "Bearer model-route-test-token"}

    try:
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            response = await client.get("/v1/models/roles", headers=headers)
            assert response.status_code == 200
            roles = response.json()["roles"]
            assert [row["role"] for row in roles] == [
                "chat", "inspection", "planning", "coding", "review"
            ]

            update = await client.put(
                "/v1/models/roles/coding",
                headers=headers,
                json={
                    "provider": "openrouter",
                    "model": "qwen/qwen3-coder-flash",
                    "reasoning_effort": "high",
                },
            )
            assert update.status_code == 200
            assert update.json()["model"] == "qwen/qwen3-coder-flash"
            assert update.json()["configured"] is True

            refreshed = await client.get("/v1/models/roles", headers=headers)
            assert refreshed.status_code == 200
            coding = next(row for row in refreshed.json()["roles"] if row["role"] == "coding")
            assert coding["model"] == "qwen/qwen3-coder-flash"
            assert coding["reasoning_effort"] == "high"
            assert coding["configured"] is True

            invalid = await client.put(
                "/v1/models/roles/coding",
                headers=headers,
                json={
                    "provider": "unknown-provider",
                    "model": "qwen/qwen3-coder-flash",
                    "reasoning_effort": "high",
                },
            )
            assert invalid.status_code == 422
    finally:
        app.dependency_overrides.pop(get_db_session, None)
        monkeypatch.undo()
        await engine.dispose()


@pytest.mark.asyncio
async def test_huggingface_model_catalog_uses_server_token_and_marks_tool_support(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from mpa_control_plane import auth, model_routes

    auth_settings = SimpleNamespace(api_token=SecretStr("hf-catalog-test-token"))
    provider_settings = SimpleNamespace(hf_token=SecretStr("synthetic-hf-token"))
    monkeypatch.setattr(auth, "get_settings", lambda: auth_settings)
    monkeypatch.setattr(model_routes, "get_settings", lambda: provider_settings)

    class FakeResponse:
        def raise_for_status(self) -> None:
            return None

        def json(self) -> dict:
            return {
                "data": [{
                    "id": "Qwen/Qwen3-4B-Instruct-2507",
                    "name": "Qwen3 4B Instruct",
                    "providers": [{
                        "name": "hf-inference",
                        "context_length": 32768,
                        "supported_parameters": ["tools", "tool_choice"],
                        "pricing": {"input": "0.000001", "output": "0.000002"},
                    }],
                }]
            }

    class FakeClient:
        def __init__(self, *args, **kwargs) -> None:
            pass

        async def __aenter__(self):
            return self

        async def __aexit__(self, *args) -> None:
            return None

        async def get(self, url: str, headers: dict[str, str]):
            assert url == "https://router.huggingface.co/v1/models"
            assert headers["Authorization"] == "Bearer synthetic-hf-token"
            return FakeResponse()

    monkeypatch.setattr(model_routes.httpx, "AsyncClient", FakeClient)

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        response = await client.get(
            "/v1/models/catalog?provider=huggingface",
            headers={"Authorization": "Bearer hf-catalog-test-token"},
        )

    assert response.status_code == 200
    payload = response.json()
    assert payload["provider"] == "huggingface"
    assert payload["models"][0]["id"] == "Qwen/Qwen3-4B-Instruct-2507"
    assert payload["models"][0]["supported_parameters"] == ["tools", "tool_choice"]



@pytest.mark.asyncio
async def test_provider_readiness_reports_openrouter_gemini_and_huggingface(monkeypatch) -> None:
    from mpa_control_plane import auth, model_routes

    monkeypatch.setattr(auth, "get_settings", lambda: SimpleNamespace(api_token=SecretStr("readiness-test-token")))
    monkeypatch.setattr(
        model_routes,
        "get_settings",
        lambda: SimpleNamespace(
            openrouter_api_key=SecretStr("or-test"),
            gemini_api_key=SecretStr("gem-test"),
            groq_api_key=SecretStr("groq-test"),
            hf_token=SecretStr("hf-test"),
        ),
    )
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        response = await client.get(
            "/v1/models/providers",
            headers={"Authorization": "Bearer readiness-test-token"},
        )
    assert response.status_code == 200
    assert response.json()["providers"] == {
        "openrouter": {"configured": True},
        "gemini": {"configured": True},
        "groq": {"configured": True},
        "huggingface": {"configured": True},
    }
