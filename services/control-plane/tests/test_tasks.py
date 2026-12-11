from types import SimpleNamespace
import json

import pytest
from httpx import ASGITransport, AsyncClient
from pydantic import SecretStr
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine
from sqlalchemy.pool import StaticPool

from mpa_control_plane import auth, tasks
from mpa_control_plane.database import get_db_session
from mpa_control_plane.main import app
from mpa_control_plane.models import Base


@pytest.mark.asyncio
async def test_project_task_idempotency_and_worker_event(monkeypatch, tmp_path) -> None:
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
    monkeypatch.setattr(
        tasks,
        "get_settings",
        lambda: SimpleNamespace(
            artifacts_root=tmp_path,
            openrouter_api_key=SecretStr("synthetic-openrouter-key"),
            gemini_api_key=SecretStr("synthetic-gemini-key"),
            groq_api_key=SecretStr("synthetic-groq-key"),
            hf_token=SecretStr("synthetic-hf-token"),
        ),
    )
    workflow_calls: list[tuple[dict, str]] = []

    async def fake_start_job(payload: dict, workflow_id: str) -> None:
        workflow_calls.append((payload, workflow_id))

    monkeypatch.setattr(tasks, "start_task_job", fake_start_job)
    headers = {"Authorization": "Bearer test-service-token"}

    try:
        async with AsyncClient(
            transport=ASGITransport(app=app),
            base_url="http://test",
        ) as client:
            project_response = await client.post(
                "/v1/projects",
                headers=headers,
                json={
                    "slug": "sample-project",
                    "name": "Sample Project",
                    "repository_url": "https://github.com/example/sample-project.git",
                    "default_branch": "main",
                },
            )
            assert project_response.status_code == 201

            second_project = await client.post(
                "/v1/projects",
                headers=headers,
                json={
                    "slug": "another-project",
                    "name": "Another Project",
                    "repository_url": "https://github.com/example/another-project.git",
                    "default_branch": "main",
                },
            )
            assert second_project.status_code == 201

            saved_memory = await client.post(
                "/v1/projects/sample-project/memory",
                headers=headers,
                json={
                    "memory_type": "decision",
                    "title": "Use isolated worktrees",
                    "content": "Every coding task must use a separate OpenHands worktree.",
                    "tags": ["architecture", "isolation"],
                    "source": "owner",
                    "confidence": 1.0,
                },
            )
            assert saved_memory.status_code == 201
            assert saved_memory.json()["memory_type"] == "decision"

            found_memory = await client.get(
                "/v1/projects/sample-project/memory",
                headers=headers,
                params={"query": "worktrees"},
            )
            assert found_memory.status_code == 200
            assert len(found_memory.json()) == 1

            isolated_memory = await client.get(
                "/v1/projects/another-project/memory",
                headers=headers,
            )
            assert isolated_memory.status_code == 200
            assert isolated_memory.json() == []

            configured_role = await client.put(
                "/v1/models/roles/coding",
                headers=headers,
                json={
                    "provider": "openrouter",
                    "model": "example/coding-model",
                    "reasoning_effort": "medium",
                },
            )
            assert configured_role.status_code == 200
            task_headers = {**headers, "Idempotency-Key": "task-request-0001"}
            task_body = {
                "project_slug": "sample-project",
                "prompt": "Add a small health endpoint and tests.",
                "task_type": "coding",
            }
            created = await client.post("/v1/tasks", headers=task_headers, json=task_body)
            assert created.status_code == 202
            first = created.json()
            assert first["status"] == "queued"
            assert len(workflow_calls) == 1
            assert workflow_calls[0][0]["project_slug"] == "sample-project"

            repeated = await client.post("/v1/tasks", headers=task_headers, json=task_body)
            assert repeated.status_code == 202
            assert repeated.json()["id"] == first["id"]
            assert len(workflow_calls) == 1

            conflict = await client.post(
                "/v1/tasks",
                headers=task_headers,
                json={**task_body, "prompt": "A different request using the same key."},
            )
            assert conflict.status_code == 409

            event = await client.post(
                "/internal/tasks/" + first["id"] + "/events",
                headers=headers,
                json={
                    "event_type": "task.completed",
                    "payload": {"summary": "Tests passed", "branch": "mpa/task-1"},
                },
            )
            assert event.status_code == 202
            assert event.json()["status"] == "completed"

            current = await client.get("/v1/tasks/" + first["id"], headers=headers)
            assert current.status_code == 200
            assert current.json()["status"] == "completed"
            assert current.json()["result"]["summary"] == "Tests passed"

            monkeypatch.setattr(
                tasks,
                "get_settings",
                lambda: SimpleNamespace(artifacts_root=tmp_path),
            )
            artifact_dir = tmp_path / "sample-project"
            artifact_dir.mkdir()
            artifact_payload = {
                "task_id": first["id"],
                "project_slug": "sample-project",
                "final_response": "Implemented and tested.",
                "git_diff": {"diff": "diff --git a/README.md b/README.md"},
                "git_changes": [{"path": "README.md", "status": "MODIFIED"}],
            }
            (artifact_dir / (first["id"] + ".json")).write_text(
                json.dumps(artifact_payload),
                encoding="utf-8",
            )
            artifact_response = await client.get(
                "/v1/tasks/" + first["id"] + "/artifact",
                headers=headers,
            )
            assert artifact_response.status_code == 200
            assert artifact_response.json()["final_response"] == "Implemented and tested."
            assert artifact_response.json()["git_changes"][0]["path"] == "README.md"
    finally:
        app.dependency_overrides.pop(get_db_session, None)
        await engine.dispose()


@pytest.mark.asyncio
async def test_free_tier_openrouter_coding_model_records_rate_limit_risk(monkeypatch, tmp_path) -> None:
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
    monkeypatch.setattr(
        tasks,
        "get_settings",
        lambda: SimpleNamespace(
            artifacts_root=tmp_path,
            openrouter_api_key=SecretStr("synthetic-openrouter-key"),
        ),
    )

    async def fake_start_job(payload: dict, workflow_id: str) -> None:
        return None

    monkeypatch.setattr(tasks, "start_task_job", fake_start_job)
    headers = {"Authorization": "Bearer test-service-token"}

    try:
        async with AsyncClient(
            transport=ASGITransport(app=app),
            base_url="http://test",
        ) as client:
            project_response = await client.post(
                "/v1/projects",
                headers=headers,
                json={
                    "slug": "free-model-project",
                    "name": "Free Model Project",
                    "repository_url": "https://github.com/example/free-model-project.git",
                    "default_branch": "main",
                },
            )
            assert project_response.status_code == 201

            configured_role = await client.put(
                "/v1/models/roles/coding",
                headers=headers,
                json={
                    "provider": "openrouter",
                    "model": "nvidia/nemotron-3.5-lightning:free",
                    "reasoning_effort": "medium",
                },
            )
            assert configured_role.status_code == 200

            created = await client.post(
                "/v1/tasks",
                headers={**headers, "Idempotency-Key": "free-model-task-0001"},
                json={
                    "project_slug": "free-model-project",
                    "prompt": "Run a tiny deterministic check.",
                    "task_type": "coding",
                },
            )
            assert created.status_code == 202

            events = await client.get(
                "/v1/tasks/" + created.json()["id"] + "/events/recent",
                headers=headers,
            )
            assert events.status_code == 200
            event_types = [item["event_type"] for item in events.json()]
            assert "task.rate_limit_risk" in event_types
    finally:
        app.dependency_overrides.pop(get_db_session, None)
        await engine.dispose()
