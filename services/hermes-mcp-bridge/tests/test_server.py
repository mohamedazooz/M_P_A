import pytest
from httpx import ASGITransport, AsyncClient

from mpa_hermes_mcp_bridge.server import BearerAuthMiddleware, _canonical_task_id, app


def test_canonical_task_id_rejects_invalid_values():
    with pytest.raises(ValueError):
        _canonical_task_id("not-a-uuid")


def test_canonical_task_id_normalizes_uuid():
    assert _canonical_task_id("00000000000040008000000000000001") == "00000000-0000-4000-8000-000000000001"


@pytest.mark.asyncio
async def test_health_endpoint_is_public():
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        response = await client.get("/healthz")
    assert response.status_code == 200
    assert response.json()["status"] == "ok"


@pytest.mark.asyncio
async def test_mcp_endpoint_requires_bearer(monkeypatch):
    monkeypatch.setattr(
        "mpa_hermes_mcp_bridge.server.get_settings",
        lambda: type("S", (), {
            "hermes_mcp_token": type("T", (), {"get_secret_value": lambda self: "test-token"})()
        })(),
    )
    protected = BearerAuthMiddleware(app)
    transport = ASGITransport(app=protected)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        response = await client.post("/mcp", json={})
    assert response.status_code == 401

@pytest.mark.asyncio
async def test_list_coding_tasks_rejects_out_of_range_limit(monkeypatch):
    captured: dict = {}

    async def fake_request(method, path, body=None, idempotency_key=None):
        captured["path"] = path
        return []

    monkeypatch.setattr(
        "mpa_hermes_mcp_bridge.server._control_plane_request", fake_request
    )
    from mpa_hermes_mcp_bridge.server import list_coding_tasks

    with pytest.raises(ValueError):
        await list_coding_tasks(limit=0)
    with pytest.raises(ValueError):
        await list_coding_tasks(limit=101)
    assert captured == {}


@pytest.mark.asyncio
async def test_list_coding_tasks_returns_normalized_list(monkeypatch):
    async def fake_request(method, path, body=None, idempotency_key=None):
        assert path == "/v1/tasks?limit=5"
        return [{"id": "00000000-0000-4000-8000-000000000001", "status": "completed"}]

    monkeypatch.setattr(
        "mpa_hermes_mcp_bridge.server._control_plane_request", fake_request
    )
    from mpa_hermes_mcp_bridge.server import list_coding_tasks

    result = await list_coding_tasks(limit=5)
    assert isinstance(result, list)
    assert result[0]["status"] == "completed"

@pytest.mark.asyncio
async def test_create_project_plan_is_scoped_and_persists_research(monkeypatch):
    from mpa_hermes_mcp_bridge import server

    calls = []

    async def fake_request(method, path, *, body=None, idempotency_key=None):
        calls.append((method, path, body, idempotency_key))
        return {"id": "plan-id", "status": "draft"}

    monkeypatch.setattr(server, "_control_plane_request", fake_request)
    result = await server.create_project_plan(
        project_slug="solana-hft",
        title="DLMM route improvements",
        summary="Inspect and improve the route builder.",
        research_summary="Official docs and maintained examples reviewed.",
        references=[{"title": "Meteora docs", "url": "https://docs.meteora.ag/"}],
        items=[{
            "title": "Inspect route builder",
            "description": "Map current behavior.",
            "priority": "high",
            "acceptance_criteria": ["Current behavior documented"],
            "execution_prompt": "Inspect code and write a report.",
        }],
    )
    assert result["status"] == "draft"
    assert calls[0][0] == "POST"
    assert calls[0][1] == "/v1/projects/solana-hft/plans"
    assert calls[0][2]["research_summary"].startswith("Official docs")
    assert calls[0][2]["references"][0]["title"] == "Meteora docs"


@pytest.mark.asyncio
async def test_plan_approval_and_execution_tools_call_separate_gates(monkeypatch):
    from uuid import uuid4
    from mpa_hermes_mcp_bridge import server

    plan_id = str(uuid4())
    calls = []

    async def fake_request(method, path, *, body=None, idempotency_key=None):
        calls.append((method, path))
        return {"id": plan_id, "status": "approved" if path.endswith("/approve") else "executing"}

    monkeypatch.setattr(server, "_control_plane_request", fake_request)
    approved = await server.approve_project_plan(plan_id)
    executed = await server.execute_project_plan(plan_id)
    assert approved["status"] == "approved"
    assert executed["status"] == "executing"
    assert calls == [
        ("POST", "/v1/plans/" + plan_id + "/approve"),
        ("POST", "/v1/plans/" + plan_id + "/execute"),
    ]


@pytest.mark.asyncio
async def test_rate_limit_middleware_returns_429_after_limit(monkeypatch):
    from mpa_hermes_mcp_bridge.server import RateLimitMiddleware

    current = {"t": 100.0}

    def fake_clock():
        return current["t"]

    async def inner_app(scope, receive, send):
        await send({"type": "http.response.start", "status": 200, "headers": []})
        await send({"type": "http.response.body", "body": b"ok"})

    limited = RateLimitMiddleware(inner_app, limit=2, clock=fake_clock)
    transport = ASGITransport(app=limited)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        assert (await client.get("/mcp")).status_code == 200
        assert (await client.get("/mcp")).status_code == 200
        blocked = await client.get("/mcp")
        assert blocked.status_code == 429
        assert int(blocked.headers["retry-after"]) >= 1
        current["t"] += 61.0
        assert (await client.get("/mcp")).status_code == 200


@pytest.mark.asyncio
async def test_rate_limit_healthz_is_never_limited():
    from mpa_hermes_mcp_bridge.server import RateLimitMiddleware

    async def inner_app(scope, receive, send):
        body = b'{"status":"ok"}'
        await send({"type": "http.response.start", "status": 200, "headers": []})
        await send({"type": "http.response.body", "body": body})

    limited = RateLimitMiddleware(inner_app, limit=1, clock=lambda: 0.0)
    transport = ASGITransport(app=limited)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        for _ in range(5):
            assert (await client.get("/healthz")).status_code == 200
