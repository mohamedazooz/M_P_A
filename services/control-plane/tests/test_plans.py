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
async def test_plan_requires_approval_and_executes_once(monkeypatch) -> None:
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
    monkeypatch.setattr(plans, "get_settings", lambda: SimpleNamespace(autonomy_mode="ask_at_milestones"))
    monkeypatch.setattr(
        auth,
        "get_settings",
        lambda: SimpleNamespace(api_token=SecretStr("test-service-token")),
    )
    dispatched = []

    async def fake_dispatch(task, project, session):
        dispatched.append(task.id)
        task.status = "queued"
        await session.commit()
        await session.refresh(task)

    monkeypatch.setattr(plans, "_dispatch_task", fake_dispatch)
    headers = {"Authorization": "Bearer test-service-token"}

    try:
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            project = await client.post(
                "/v1/projects",
                headers=headers,
                json={
                    "slug": "plan-project",
                    "name": "Plan Project",
                    "repository_url": "https://github.com/example/plan-project.git",
                    "default_branch": "main",
                },
            )
            assert project.status_code == 201

            created = await client.post(
                "/v1/projects/plan-project/plans",
                headers=headers,
                json={
                    "title": "Research and implement feature",
                    "summary": "A scoped implementation plan.",
                    "research_summary": "Reviewed official docs and OSS references.",
                    "references": [{"title": "Official docs", "url": "https://example.com/docs"}],
                    "items": [
                        {
                            "title": "Inspect current architecture",
                            "description": "Map current behavior.",
                            "priority": "high",
                            "acceptance_criteria": ["Existing behavior documented"],
                            "execution_prompt": "Inspect the repository and summarize architecture.",
                        },
                        {
                            "title": "Implement and test",
                            "description": "Make the change safely.",
                            "priority": "critical",
                            "acceptance_criteria": ["Relevant tests pass"],
                            "execution_prompt": "Implement with regression tests.",
                        },
                    ],
                },
            )
            assert created.status_code == 201
            draft = created.json()
            assert draft["status"] == "draft"
            assert len(draft["items"]) == 2

            rejected = await client.post("/v1/plans/" + draft["id"] + "/execute", headers=headers)
            assert rejected.status_code == 409

            approved = await client.post("/v1/plans/" + draft["id"] + "/approve", headers=headers)
            assert approved.status_code == 200
            assert approved.json()["status"] == "approved"

            executed = await client.post("/v1/plans/" + draft["id"] + "/execute", headers=headers)
            assert executed.status_code == 202
            assert executed.json()["task_status"] == "queued"
            assert len(dispatched) == 1

            repeated = await client.post("/v1/plans/" + draft["id"] + "/execute", headers=headers)
            assert repeated.status_code == 202
            assert repeated.json()["task_id"] == executed.json()["task_id"]
            assert len(dispatched) == 1

            completion = await client.post(
                "/internal/tasks/" + executed.json()["task_id"] + "/events",
                headers=headers,
                json={"event_type": "task.completed", "payload": {"summary": "All checks passed"}},
            )
            assert completion.status_code == 202

            plan_list = await client.get("/v1/projects/plan-project/plans", headers=headers)
            assert plan_list.status_code == 200
            assert plan_list.json()[0]["status"] == "completed"
    finally:
        app.dependency_overrides.pop(get_db_session, None)
        await engine.dispose()
