from types import SimpleNamespace

import pytest
from httpx import ASGITransport, AsyncClient
from pydantic import SecretStr
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine
from sqlalchemy.pool import StaticPool

from mpa_control_plane import auth
from mpa_control_plane.database import get_db_session
from mpa_control_plane.main import app
from mpa_control_plane.models import Base


@pytest.mark.asyncio
async def test_session_crud_lifecycle(monkeypatch) -> None:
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
        lambda: SimpleNamespace(api_token=SecretStr("test-service-token")),
    )
    headers = {"Authorization": "Bearer test-service-token"}

    try:
        async with AsyncClient(
            transport=ASGITransport(app=app),
            base_url="http://test",
        ) as client:
            created = await client.post(
                "/v1/sessions", headers=headers, json={"title": "Checkout refactor"}
            )
            assert created.status_code == 201
            body = created.json()
            assert body["title"] == "Checkout refactor"
            assert body["archived"] is False
            session_id = body["id"]

            listed = await client.get("/v1/sessions", headers=headers)
            assert listed.status_code == 200
            assert [row["id"] for row in listed.json()] == [session_id]

            renamed = await client.patch(
                "/v1/sessions/" + session_id,
                headers=headers,
                json={"title": "Payments refactor", "archived": True},
            )
            assert renamed.status_code == 200
            assert renamed.json()["title"] == "Payments refactor"
            assert renamed.json()["archived"] is True

            archived_hidden = await client.get("/v1/sessions", headers=headers)
            assert archived_hidden.json() == []
            archived_visible = await client.get(
                "/v1/sessions?include_archived=true", headers=headers
            )
            assert len(archived_visible.json()) == 1

            deleted = await client.delete("/v1/sessions/" + session_id, headers=headers)
            assert deleted.status_code == 200
            empty = await client.get(
                "/v1/sessions?include_archived=true", headers=headers
            )
            assert empty.json() == []
    finally:
        app.dependency_overrides.pop(get_db_session, None)


@pytest.mark.asyncio
async def test_session_routes_require_authentication() -> None:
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
    monkeypatch_settings = SimpleNamespace(api_token=SecretStr("test-service-token"))
    original = auth.get_settings

    try:
        async with AsyncClient(
            transport=ASGITransport(app=app),
            base_url="http://test",
        ) as client:
            assert (await client.post("/v1/sessions", json={})).status_code == 401
            assert (await client.get("/v1/sessions")).status_code == 401

            auth.get_settings = lambda: monkeypatch_settings
            headers = {"Authorization": "Bearer test-service-token"}
            created = await client.post("/v1/sessions", headers=headers, json={})
            assert created.status_code == 201
            session_id = created.json()["id"]

            auth.get_settings = lambda: SimpleNamespace(api_token=SecretStr("other-token"))
            assert (
                await client.patch(
                    "/v1/sessions/" + session_id, headers=headers, json={"title": "x"}
                )
            ).status_code == 401
            assert (
                await client.delete("/v1/sessions/" + session_id, headers=headers)
            ).status_code == 401
    finally:
        auth.get_settings = original
        app.dependency_overrides.pop(get_db_session, None)


@pytest.mark.asyncio
async def test_session_defaults_and_blank_title_rejected(monkeypatch) -> None:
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
        lambda: SimpleNamespace(api_token=SecretStr("test-service-token")),
    )
    headers = {"Authorization": "Bearer test-service-token"}

    try:
        async with AsyncClient(
            transport=ASGITransport(app=app),
            base_url="http://test",
        ) as client:
            created = await client.post("/v1/sessions", headers=headers, json={})
            assert created.status_code == 201
            assert created.json()["title"] == "Session"

            blank = await client.post(
                "/v1/sessions", headers=headers, json={"title": "   "}
            )
            assert blank.status_code == 422

            missing = await client.patch(
                "/v1/sessions/00000000-0000-4000-8000-000000000009",
                headers=headers,
                json={"title": "x"},
            )
            assert missing.status_code == 404
    finally:
        app.dependency_overrides.pop(get_db_session, None)
