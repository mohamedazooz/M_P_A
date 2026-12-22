from types import SimpleNamespace

import pytest
from starlette.websockets import WebSocketDisconnect

from fastapi.testclient import TestClient
from pydantic import SecretStr

from mpa_control_plane import auth, main

client = TestClient(main.app)


class FakeResponse:
    def raise_for_status(self) -> None:
        return None

    def json(self) -> dict:
        return {"value": "ek_ephemeral-test", "expires_at": 1_800_000_000, "session": {"type": "realtime"}}


class FakeAsyncClient:
    last_payload: dict | None = None

    def __init__(self, timeout: float) -> None:
        assert timeout == 15.0

    async def __aenter__(self):
        return self

    async def __aexit__(self, *_args):
        return None

    async def post(self, url: str, *, headers: dict, json: dict) -> FakeResponse:
        assert url.endswith("/v1/realtime/client_secrets")
        assert headers["Authorization"] == "Bearer server-only-key"
        assert json["expires_after"] == {"anchor": "created_at", "seconds": 600}
        type(self).last_payload = json
        return FakeResponse()



class FakeElevenLabsResponse:
    def raise_for_status(self) -> None:
        return None

    def json(self) -> dict:
        return {
            "token": "short-lived-elevenlabs-conversation-token",
            "conversation_id": "conversation-test-id",
        }


class FakeElevenLabsClient:
    last_request: dict | None = None

    def __init__(self, *, timeout, follow_redirects: bool) -> None:
        assert timeout.connect == 3.0
        assert follow_redirects is False

    async def __aenter__(self):
        return self

    async def __aexit__(self, *_args):
        return None

    async def get(self, url: str, *, headers: dict, params: dict) -> FakeElevenLabsResponse:
        type(self).last_request = {"url": url, "headers": headers, "params": params}
        return FakeElevenLabsResponse()


def test_voice_stream_requires_authenticated_owner_and_csrf() -> None:
    with pytest.raises(WebSocketDisconnect) as disconnected:
        with client.websocket_connect(
            "/v1/voice/stream",
            subprotocols=["mpa.voice.v1"],
        ):
            pass

    assert disconnected.value.code == 4401


def test_health_is_public() -> None:
    response = client.get("/healthz")
    assert response.status_code == 200
    assert response.json()["status"] == "ok"


def test_realtime_endpoint_requires_authentication(monkeypatch) -> None:
    settings = SimpleNamespace(api_token=SecretStr("local-test-token"))
    monkeypatch.setattr(auth, "get_settings", lambda: settings)
    response = client.post("/v1/realtime/client-secret")
    assert response.status_code == 401


def test_realtime_endpoint_returns_only_ephemeral_secret(monkeypatch) -> None:
    settings = SimpleNamespace(
        api_token=SecretStr("local-test-token"),
        openai_api_key=SecretStr("server-only-key"),
        realtime_model="gpt-realtime-2.1",
        realtime_client_secret_ttl_seconds=600,
    )
    monkeypatch.setattr(auth, "get_settings", lambda: settings)
    monkeypatch.setattr(main, "get_settings", lambda: settings)
    monkeypatch.setattr(main.httpx, "AsyncClient", FakeAsyncClient)

    response = client.post(
        "/v1/realtime/client-secret",
        headers={"Authorization": "Bearer local-test-token"},
    )

    assert response.status_code == 200
    assert response.json()["client_secret"] == "ek_ephemeral-test"
    assert "server-only-key" not in response.text
    session = FakeAsyncClient.last_payload["session"]
    assert [tool["name"] for tool in session["tools"]] == [
        "delegate_to_hermes",
        "list_projects",
        "search_project_memory",
        "save_project_memory",
        "start_coding_task",
        "get_coding_task",
        "cancel_coding_task",
        "get_hermes_run",
        "stop_hermes_run",
    ]
    assert session["tool_choice"] == "auto"
    assert session["model"] == "gpt-realtime-2.1"
    assert session["audio"]["input"]["transcription"]["model"] == "gpt-live-transcribe"
    assert session["audio"]["input"]["turn_detection"]["type"] == "semantic_vad"
    assert "Exa and Firecrawl MCP" in session["instructions"]



def test_system_status_requires_authentication() -> None:
    response = client.get("/v1/system/status")
    assert response.status_code == 401


def test_elevenlabs_token_route_requires_auth(monkeypatch) -> None:
    settings = SimpleNamespace(api_token=SecretStr("elevenlabs-test-token"))
    monkeypatch.setattr(auth, "get_settings", lambda: settings)
    response = client.post("/v1/elevenlabs/conversation-token")
    assert response.status_code == 401


def test_elevenlabs_token_route_returns_only_ephemeral_token(monkeypatch) -> None:
    settings = SimpleNamespace(
        api_token=SecretStr("elevenlabs-test-token"),
        elevenlabs_api_key=SecretStr("server-only-elevenlabs-key"),
        elevenlabs_agent_id="private-agent-id",
    )
    monkeypatch.setattr(auth, "get_settings", lambda: settings)
    monkeypatch.setattr(main, "get_settings", lambda: settings)
    monkeypatch.setattr(main.httpx, "AsyncClient", FakeElevenLabsClient)

    response = client.post(
        "/v1/elevenlabs/conversation-token",
        headers={"Authorization": "Bearer elevenlabs-test-token"},
    )

    assert response.status_code == 200
    assert response.json() == {
        "token": "short-lived-elevenlabs-conversation-token",
        "conversation_id": "conversation-test-id",
    }
    assert response.headers["cache-control"] == "no-store, private"
    assert "server-only-elevenlabs-key" not in response.text
    assert FakeElevenLabsClient.last_request == {
        "url": "https://api.elevenlabs.io/v1/convai/conversation/token",
        "headers": {"xi-api-key": "server-only-elevenlabs-key"},
        "params": {"agent_id": "private-agent-id"},
    }


def test_elevenlabs_token_route_requires_server_configuration(monkeypatch) -> None:
    settings = SimpleNamespace(
        api_token=SecretStr("elevenlabs-test-token"),
        elevenlabs_api_key=SecretStr(""),
        elevenlabs_agent_id="",
    )
    monkeypatch.setattr(auth, "get_settings", lambda: settings)
    monkeypatch.setattr(main, "get_settings", lambda: settings)
    response = client.post(
        "/v1/elevenlabs/conversation-token",
        headers={"Authorization": "Bearer elevenlabs-test-token"},
    )
    assert response.status_code == 503
