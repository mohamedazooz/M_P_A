from types import SimpleNamespace

import pytest
from httpx import ASGITransport, AsyncClient
from pydantic import SecretStr
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine
from sqlalchemy.pool import StaticPool

from mpa_control_plane import auth, plans
from mpa_control_plane.database import get_db_session
from mpa_control_plane.main import app
from mpa_control_plane.models import Base


@pytest.mark.asyncio
async def test_continuous_mode_executes_draft_plan_without_approval(monkeypatch) -> None:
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
        lambda: SimpleNamespace(api_token=SecretStr("continuous-test-token")),
    )
    monkeypatch.setattr(
        plans,
        "get_settings",
        lambda: SimpleNamespace(autonomy_mode="continuous"),
    )
    dispatched: list[str] = []

    async def fake_dispatch(task, project, session):
        dispatched.append(str(task.id))
        task.status = "queued"
        await session.commit()
        await session.refresh(task)

    monkeypatch.setattr(plans, "_dispatch_task", fake_dispatch)
    headers = {"Authorization": "Bearer continuous-test-token"}

    try:
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            project = await client.post(
                "/v1/projects",
                headers=headers,
                json={
                    "slug": "continuous-project",
                    "name": "Continuous Project",
                    "repository_url": "https://github.com/example/continuous-project.git",
                    "default_branch": "main",
                },
            )
            assert project.status_code == 201

            created = await client.post(
                "/v1/projects/continuous-project/plans",
                headers=headers,
                json={
                    "title": "Implement routine work",
                    "summary": "A project-scoped routine change.",
                    "items": [{
                        "title": "Inspect and implement",
                        "description": "Stay within the selected project.",
                        "priority": "high",
                        "acceptance_criteria": ["Tests pass"],
                        "execution_prompt": "Implement and verify.",
                    }],
                },
            )
            assert created.status_code == 201
            plan_id = created.json()["id"]
            assert created.json()["status"] == "draft"

            executed = await client.post(f"/v1/plans/{plan_id}/execute", headers=headers)
            assert executed.status_code == 202
            assert executed.json()["task_status"] == "queued"
            assert executed.json()["plan"]["status"] == "executing"
            assert len(dispatched) == 1
    finally:
        app.dependency_overrides.pop(get_db_session, None)
        await engine.dispose()
