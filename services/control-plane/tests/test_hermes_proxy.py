from types import SimpleNamespace

import pytest
from fastapi import HTTPException
from pydantic import SecretStr

from mpa_control_plane import hermes_proxy
from mpa_control_plane.hermes_proxy import HermesGatewayClient, HermesRunRequest


class FakeResponse:
    status_code = 202
    content = b'{"run_id":"run_123","status":"started"}'

    def raise_for_status(self) -> None:
        return None

    def json(self) -> dict:
        return {"run_id": "run_123", "status": "started"}


class FakeAsyncClient:
    last_request: dict | None = None

    def __init__(self, timeout) -> None:
        self.timeout = timeout

    async def __aenter__(self):
        return self

    async def __aexit__(self, *_args):
        return None

    async def post(self, url: str, *, headers: dict, json: dict) -> FakeResponse:
        type(self).last_request = {"url": url, "headers": headers, "json": json}
        return FakeResponse()


@pytest.mark.asyncio
async def test_start_run_uses_server_key_and_idempotency(monkeypatch) -> None:
    monkeypatch.setattr(hermes_proxy.httpx, "AsyncClient", FakeAsyncClient)
    settings = SimpleNamespace(
        hermes_api_server_url="http://hermes:8642/",
        hermes_api_server_key=SecretStr("hermes-server-key"),
    )
    client = HermesGatewayClient(settings)

    result = await client.start_run(
        HermesRunRequest(input="Review the current project", project_slug="solana-arb", session_id="session-abc"),
        idempotency_key="req-unique-001",
    )

    request = FakeAsyncClient.last_request
    assert result["run_id"] == "run_123"
    assert request["url"] == "http://hermes:8642/v1/runs"
    assert request["headers"]["Authorization"] == "Bearer hermes-server-key"
    assert request["headers"]["Idempotency-Key"] == "req-unique-001"
    assert request["headers"]["X-Hermes-Session-Key"] == "mpa:owner:web:project:solana-arb:session:session-abc"
    assert request["json"] == {"input": "Review the current project", "session_id": "session-abc"}


@pytest.mark.asyncio
async def test_start_run_rejects_invalid_idempotency_key() -> None:
    settings = SimpleNamespace(
        hermes_api_server_url="http://hermes:8642",
        hermes_api_server_key=SecretStr("hermes-server-key"),
    )
    client = HermesGatewayClient(settings)
    with pytest.raises(HTTPException) as exc_info:
        await client.start_run(HermesRunRequest(input="hello"), idempotency_key="")
    assert exc_info.value.status_code == 400
