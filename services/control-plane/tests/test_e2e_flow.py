"""End-to-end HTTP journey across the control-plane API surface.

Composes the real FastAPI application (auth, sessions, projects, memory,
plans, tasks, artifacts, internal worker events) over an in-memory SQLite
database and drives it exactly as the web UI, the MCP bridge, and the task
worker would: over HTTP with bearer service tokens and an owner browser
session protected by CSRF.
"""

import json
from types import SimpleNamespace

import pytest
from argon2 import PasswordHasher
from httpx import ASGITransport, AsyncClient
from pydantic import SecretStr
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine
from sqlalchemy.pool import StaticPool

from mpa_control_plane import auth, main, plans, tasks
from mpa_control_plane.database import get_db_session
from mpa_control_plane.models import Base

PASSWORD = "correct horse battery staple"
SERVICE_TOKEN = "e2e-service-token"


def _settings_stub(**overrides):
    base = dict(
        api_token=SecretStr(SERVICE_TOKEN),
        session_secret=SecretStr("e2e-session-secret-with-enough-entropy"),
        owner_password_hash=SecretStr(PasswordHasher().hash(PASSWORD)),
        environment="development",
        hermes_api_server_url="http://127.0.0.1:8642",
        hermes_api_server_key=SecretStr(""),
    )
    base.update(overrides)
    return SimpleNamespace(**base)

@pytest.mark.asyncio
async def test_full_control_plane_e2e_journey(monkeypatch, tmp_path) -> None:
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

    monkeypatch.setattr(plans, "get_settings", lambda: _settings_stub(autonomy_mode="ask_at_milestones"))
    monkeypatch.setattr(auth, "get_settings", lambda: _settings_stub())
    monkeypatch.setattr(main, "get_settings", lambda: _settings_stub())
    monkeypatch.setattr(tasks, "get_settings", lambda: _settings_stub(artifacts_root=tmp_path, openrouter_api_key=SecretStr("synthetic-openrouter-key"), gemini_api_key=SecretStr("synthetic-gemini-key"), hf_token=SecretStr("synthetic-hf-token")))

    dispatched: list[str] = []
    cancelled: list[str] = []

    async def fake_start_job(payload, workflow_id):
        dispatched.append(workflow_id)

    async def fake_cancel_job(workflow_id):
        cancelled.append(workflow_id)

    monkeypatch.setattr(tasks, "start_task_job", fake_start_job)
    monkeypatch.setattr(tasks, "cancel_task_job", fake_cancel_job)

    async def fake_dispatch(task, project, session):
        task.status = "queued"
        await session.commit()
        await session.refresh(task)

    monkeypatch.setattr(plans, "_dispatch_task", fake_dispatch)

    service = {"Authorization": "Bearer " + SERVICE_TOKEN}

    try:
        async with AsyncClient(transport=ASGITransport(app=app), base_url="https://test") as client:
            # --- public surface + auth boundaries ---
            assert (await client.get("/healthz")).status_code == 200
            assert (await client.get("/v1/system/status")).status_code == 401
            assert (await client.get("/v1/tasks", headers=service)).status_code == 200

            assert (await client.post("/v1/auth/login", json={"password": "wrong"})).status_code == 401
            login = await client.post("/v1/auth/login", json={"password": PASSWORD})
            assert login.status_code == 200
            csrf = login.json()["csrf_token"]

            me = await client.get("/v1/auth/me")
            assert me.status_code == 200 and me.json()["user_id"] == "owner"

            assert (await client.post("/v1/auth/logout")).status_code == 401
            assert (await client.post("/v1/auth/logout", headers={"X-CSRF-Token": csrf})).status_code == 200
            assert (await client.get("/v1/auth/me")).status_code == 401

            # re-login for owner-session write path
            csrf = (await client.post("/v1/auth/login", json={"password": PASSWORD})).json()["csrf_token"]
            owner = {"X-CSRF-Token": csrf}

            # --- owner session CRUD (browser write path) ---
            created_session = await client.post("/v1/sessions", headers=owner, json={"title": "E2E Session"})
            assert created_session.status_code == 201
            session_id = created_session.json()["id"]
            listed = await client.get("/v1/sessions")
            assert listed.status_code == 200 and any(s["id"] == session_id for s in listed.json())
            patched = await client.patch(f"/v1/sessions/{session_id}", headers=owner, json={"title": "Renamed"})
            assert patched.status_code == 200 and patched.json()["title"] == "Renamed"
            assert (await client.delete(f"/v1/sessions/{session_id}", headers=owner)).status_code == 200
            # --- project lifecycle (service token) ---
            project = await client.post("/v1/projects", headers=service, json={
                "slug": "e2e-project",
                "name": "E2E Project",
                "repository_url": "https://github.com/example/e2e-project.git",
                "default_branch": "main",
            })
            assert project.status_code == 201
            duplicate = await client.post("/v1/projects", headers=service, json={
                "slug": "e2e-project",
                "name": "E2E Project",
                "repository_url": "https://github.com/example/e2e-project.git",
                "default_branch": "main",
            })
            assert duplicate.status_code == 409

            other = await client.post("/v1/projects", headers=service, json={
                "slug": "e2e-other",
                "name": "E2E Other",
                "repository_url": "https://github.com/example/e2e-other.git",
                "default_branch": "main",
            })
            assert other.status_code == 201

            projects = await client.get("/v1/projects", headers=service)
            assert projects.status_code == 200
            assert {p["slug"] for p in projects.json()} >= {"e2e-project", "e2e-other"}

            # --- memory save + scoped search ---
            saved = await client.post("/v1/projects/e2e-project/memory", headers=service, json={
                "memory_type": "decision",
                "title": "Use isolated worktrees",
                "content": "Each coding task runs in its own OpenHands worktree.",
                "tags": ["architecture"],
                "source": "owner",
                "confidence": 1.0,
            })
            assert saved.status_code == 201
            found = await client.get("/v1/projects/e2e-project/memory", headers=service, params={"query": "worktrees"})
            assert found.status_code == 200 and len(found.json()) == 1
            isolated = await client.get("/v1/projects/e2e-other/memory", headers=service)
            assert isolated.status_code == 200 and isolated.json() == []

            # --- plan draft -> approval gate -> execute -> completion ---
            draft_resp = await client.post("/v1/projects/e2e-project/plans", headers=service, json={
                "title": "Implement E2E feature",
                "summary": "Scoped plan.",
                "research_summary": "Reviewed docs.",
                "references": [{"title": "Docs", "url": "https://example.com"}],
                "items": [{
                    "title": "Add endpoint",
                    "description": "Add and test.",
                    "priority": "high",
                    "acceptance_criteria": ["Tests pass"],
                    "execution_prompt": "Implement with tests.",
                }],
            })
            assert draft_resp.status_code == 201
            draft = draft_resp.json()
            assert draft["status"] == "draft"

            rejected = await client.post(f"/v1/plans/{draft['id']}/execute", headers=service)
            assert rejected.status_code == 409

            approved = await client.post(f"/v1/plans/{draft['id']}/approve", headers=service)
            assert approved.status_code == 200 and approved.json()["status"] == "approved"

            executed = await client.post(f"/v1/plans/{draft['id']}/execute", headers=service)
            assert executed.status_code == 202
            plan_task_id = executed.json()["task_id"]
            assert executed.json()["task_status"] == "queued"

            repeated = await client.post(f"/v1/plans/{draft['id']}/execute", headers=service)
            assert repeated.status_code == 202 and repeated.json()["task_id"] == plan_task_id

            completed = await client.post(
                f"/internal/tasks/{plan_task_id}/events",
                headers=service,
                json={"event_type": "task.completed", "payload": {"summary": "done"}},
            )
            assert completed.status_code == 202 and completed.json()["status"] == "completed"

            plan_list = await client.get("/v1/projects/e2e-project/plans", headers=service)
            assert plan_list.status_code == 200 and plan_list.json()[0]["status"] == "completed"

            # --- direct task lifecycle with idempotency ---
            configured_role = await client.put(
                "/v1/models/roles/coding",
                headers=service,
                json={
                    "provider": "openrouter",
                    "model": "example/coding-model",
                    "reasoning_effort": "medium",
                },
            )
            assert configured_role.status_code == 200
            task_headers = {**service, "Idempotency-Key": "e2e-task-0001"}
            task_body = {"project_slug": "e2e-project", "prompt": "Add a health endpoint and tests.", "task_type": "coding"}
            created_task = await client.post("/v1/tasks", headers=task_headers, json=task_body)
            assert created_task.status_code == 202
            task = created_task.json()
            assert task["status"] == "queued"
            task_id = task["id"]

            replay = await client.post("/v1/tasks", headers=task_headers, json=task_body)
            assert replay.status_code == 202 and replay.json()["id"] == task_id

            conflict = await client.post("/v1/tasks", headers=task_headers, json={**task_body, "prompt": "Different."})
            assert conflict.status_code == 409

            started = await client.post(
                f"/internal/tasks/{task_id}/events",
                headers=service,
                json={"event_type": "task.started", "payload": {}},
            )
            assert started.status_code == 202 and started.json()["status"] == "running"

            recent = await client.get(f"/v1/tasks/{task_id}/events/recent", headers=service)
            assert recent.status_code == 200 and len(recent.json()) >= 2

            finished = await client.post(
                f"/internal/tasks/{task_id}/events",
                headers=service,
                json={"event_type": "task.completed", "payload": {"summary": "Tests passed"}},
            )
            assert finished.status_code == 202

            current = await client.get(f"/v1/tasks/{task_id}", headers=service)
            assert current.status_code == 200
            assert current.json()["status"] == "completed"
            assert current.json()["result"]["summary"] == "Tests passed"

            # --- artifact read (integrity-checked) ---
            artifact_dir = tmp_path / "e2e-project"
            artifact_dir.mkdir()
            artifact = {
                "task_id": task_id,
                "project_slug": "e2e-project",
                "final_response": "Implemented and tested.",
                "git_changes": [{"path": "README.md", "status": "MODIFIED"}],
            }
            (artifact_dir / (task_id + ".json")).write_text(json.dumps(artifact), encoding="utf-8")
            artifact_resp = await client.get(f"/v1/tasks/{task_id}/artifact", headers=service)
            assert artifact_resp.status_code == 200
            assert artifact_resp.json()["final_response"] == "Implemented and tested."

            # --- cancellation path (queued task) + terminal guard ---
            cancel_headers = {**service, "Idempotency-Key": "e2e-task-0002"}
            cancel_body = {"project_slug": "e2e-project", "prompt": "Cancel me before start.", "task_type": "coding"}
            cancel_task = await client.post("/v1/tasks", headers=cancel_headers, json=cancel_body)
            assert cancel_task.status_code == 202
            cancel_id = cancel_task.json()["id"]

            cancel_resp = await client.post(f"/v1/tasks/{cancel_id}/cancel", headers=service)
            assert cancel_resp.status_code == 200
            assert cancel_resp.json()["status"] == "cancelled"
            assert cancelled and cancelled[-1] == "mpa-task-" + cancel_id

            terminal = await client.post(f"/v1/tasks/{cancel_id}/cancel", headers=service)
            assert terminal.status_code == 409

            # --- Hermes proxy fail-closed when provider not configured ---
            hermes = await client.post(
                "/v1/hermes/runs",
                headers={**service, "Idempotency-Key": "e2e-hermes-1"},
                json={"input": "Research the topic."},
            )
            assert hermes.status_code == 409
            assert "Choose a provider and model" in hermes.json()["detail"]
    finally:
        app.dependency_overrides.pop(get_db_session, None)
        await engine.dispose()