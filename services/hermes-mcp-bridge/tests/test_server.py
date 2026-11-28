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
