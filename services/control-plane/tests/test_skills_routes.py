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
async def test_owner_can_create_update_enable_and_delete_prompt_skills(monkeypatch):
    engine = create_async_engine(
        "sqlite+aiosqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    async with engine.begin() as connection:
        await connection.run_sync(Base.metadata.create_all)
    factory = async_sessionmaker(engine, expire_on_commit=False)

    async def override_db():
        async with factory() as session:
            yield session

    app.dependency_overrides[get_db_session] = override_db
    monkeypatch.setattr(auth, "get_settings", lambda: SimpleNamespace(api_token=SecretStr("skills-test-token")))
    headers = {"Authorization": "Bearer skills-test-token"}

    try:
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            initial = await client.get("/v1/skills", headers=headers)
            assert initial.status_code == 200
            assert initial.json() == []

            created = await client.post(
                "/v1/skills",
                headers=headers,
                json={
                    "id": "repo_inspector",
                    "name": "Repository Inspector",
                    "description": "Checks project structure and invariants.",
                    "instructions": "Inspect the repository, preserve user changes, run focused tests, and report evidence.",
                    "mode": "plan_execute",
                    "enabled": True,
                },
            )
            assert created.status_code == 201
            assert created.json()["enabled"] is True

            disabled = await client.put(
                "/v1/skills/repo_inspector",
                headers=headers,
                json={
                    "name": "Repository Auditor",
                    "description": "Audits project changes.",
                    "instructions": "Inspect each change, look for security regressions, and report file-level evidence.",
                    "mode": "both",
                    "enabled": False,
                },
            )
            assert disabled.status_code == 200
            assert disabled.json()["enabled"] is False
            assert disabled.json()["mode"] == "both"

            listed = await client.get("/v1/skills", headers=headers)
            assert listed.status_code == 200
            assert listed.json()[0]["name"] == "Repository Auditor"

            deleted = await client.delete("/v1/skills/repo_inspector", headers=headers)
            assert deleted.status_code == 200
            assert deleted.json()["status"] == "deleted"

            missing = await client.get("/v1/skills", headers=headers)
            assert missing.status_code == 200
            assert missing.json() == []
    finally:
        app.dependency_overrides.pop(get_db_session, None)
        await engine.dispose()
