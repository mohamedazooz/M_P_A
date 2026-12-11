from types import SimpleNamespace

import httpx
import pytest
from fastapi import HTTPException
from httpx import ASGITransport, AsyncClient
from pydantic import SecretStr

from mpa_control_plane import auth, integration_routes
from mpa_control_plane.main import app


@pytest.mark.asyncio
async def test_integrations_status_returns_only_readiness_flags(monkeypatch):
    monkeypatch.setattr(
        auth,
        "get_settings",
        lambda: SimpleNamespace(api_token=SecretStr("integration-test-token")),
    )
    monkeypatch.setattr(
        integration_routes,
        "get_settings",
        lambda: SimpleNamespace(
            n8n_mcp_server_url="https://example.test/mcp",
            n8n_mcp_api_key=SecretStr("n8n-test"),
            openrouter_api_key=SecretStr("or-test"),
            gemini_api_key=SecretStr(""),
            groq_api_key=SecretStr("groq-test"),
            hf_token=SecretStr("hf-test"),
        ),
    )

    async def fake_worker_request(path, payload=None, *, timeout=180.0):
        assert path == "/internal/integrations/status"
        return {
            "kaggle_configured": True,
            "huggingface_configured": True,
            "kaggle_cli_installed": True,
            "hf_cli_installed": True,
        }

    monkeypatch.setattr(integration_routes, "_worker_request", fake_worker_request)
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        response = await client.get(
            "/v1/integrations/status",
            headers={"Authorization": "Bearer integration-test-token"},
        )

    assert response.status_code == 200
    payload = response.json()
    assert payload["kaggle_configured"] is True
    assert payload["n8n_configured"] is True
    assert payload["providers"] == {
        "openrouter": True,
        "gemini": False,
        "groq": True,
        "huggingface": True,
    }
    assert "n8n-test" not in response.text


@pytest.mark.asyncio
async def test_worker_request_preserves_validation_detail_list(monkeypatch):
    detail = [
        {
            "type": "missing",
            "loc": ["body", "notebook_path"],
            "msg": "Field required",
            "input": {},
        }
    ]
    monkeypatch.setattr(
        integration_routes,
        "get_settings",
        lambda: SimpleNamespace(
            api_token=SecretStr("integration-test-token"),
            task_dispatcher_url="http://task-worker.test",
        ),
    )

    class FakeClient:
        def __init__(self, *args, **kwargs):
            pass

        async def __aenter__(self):
            return self

        async def __aexit__(self, exc_type, exc, tb):
            return False

        async def request(self, method, url, headers=None, json=None):
            return httpx.Response(
                422,
                json={"detail": detail},
                request=httpx.Request(method, url),
            )

    monkeypatch.setattr(integration_routes.httpx, "AsyncClient", FakeClient)

    with pytest.raises(HTTPException) as exc_info:
        await integration_routes._worker_request("/internal/integrations/kaggle/kernels/push", {})

    assert exc_info.value.status_code == 422
    assert exc_info.value.detail == detail
