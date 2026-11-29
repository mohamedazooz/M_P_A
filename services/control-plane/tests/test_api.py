from types import SimpleNamespace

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
