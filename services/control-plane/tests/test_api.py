from types import SimpleNamespace

from fastapi.testclient import TestClient
from pydantic import SecretStr

from mpa_control_plane import auth, main

client = TestClient(main.app)


def _live_settings() -> SimpleNamespace:
    return SimpleNamespace(
        api_token=SecretStr("live-test-token"),
        openai_api_key=SecretStr("server-only-openai-key"),
        live_model="gpt-live-1.2",
        live_voice="yomna",
    )


def test_live_session_requires_authentication(monkeypatch) -> None:
    settings = _live_settings()
    monkeypatch.setattr(auth, "get_settings", lambda: settings)
    response = client.post(
        "/v1/live/sessions",
        json={"sdp": "v=0\r\no=- 123456 2 IN IP4 127.0.0.1\r\n"},
    )
    assert response.status_code == 401


def test_live_session_creates_yomna_webrtc_and_keeps_key_server_side(monkeypatch) -> None:
    settings = _live_settings()
    monkeypatch.setattr(auth, "get_settings", lambda: settings)
    monkeypatch.setattr(main, "get_settings", lambda: settings)

    captured: dict = {}
    async def fake_create_session(api_key: str, payload: dict) -> dict:
        captured["api_key"] = api_key
        captured["payload"] = payload
        return {"session_id": "live_session_test", "sdp": "v=0\r\na=answer\r\n"}

    def fake_start_sideband(session_id: str, api_key: str, backend_handler) -> None:
        captured["sideband"] = (session_id, api_key, callable(backend_handler))

    monkeypatch.setattr(main, "create_openai_live_session", fake_create_session)
    monkeypatch.setattr(main, "start_live_sideband", fake_start_sideband)

    response = client.post(
        "/v1/live/sessions",
        headers={"Authorization": "Bearer live-test-token"},
        json={
            "sdp": "v=0\r\no=- 123456 2 IN IP4 127.0.0.1\r\ns=-\r\n",
            "project_slug": "solana-hft",
            "mpa_session_id": "chat-session-1",
            "mode": "plan_execute",
        },
    )

    assert response.status_code == 200
    assert response.json() == {
        "session_id": "live_session_test",
        "sdp": "v=0\r\na=answer\r\n",
        "model": "gpt-live-1.2",
        "voice": "yomna",
    }
    assert response.headers["cache-control"] == "no-store, private"
    assert "server-only-openai-key" not in response.text

    session = captured["payload"]["session"]
    assert session["model"] == "gpt-live-1.2"
    assert session["audio"]["output"]["voice"] == "yomna"
    assert session["delegation"] == {"type": "client", "acknowledgement_delay_ms": 800}
    assert session["speech_eagerness"] == "medium"
    assert session["client"]["data_channel"]["allowed_client_events"] == ["session.close"]
    assert "ليلى" in session["instructions"]
    greeting = session["input"][0]
    assert greeting["role"] == "developer"
    assert "تحية مصرية" in greeting["content"][0]["text"]
    assert "server-only-openai-key" not in str(captured["payload"])
    assert captured["sideband"] == ("live_session_test", "server-only-openai-key", True)


def test_live_session_requires_openai_server_key(monkeypatch) -> None:
    settings = _live_settings()
    settings.openai_api_key = SecretStr("")
    monkeypatch.setattr(auth, "get_settings", lambda: settings)
    monkeypatch.setattr(main, "get_settings", lambda: settings)

    response = client.post(
        "/v1/live/sessions",
        headers={"Authorization": "Bearer live-test-token"},
        json={"sdp": "v=0\r\no=- 123456 2 IN IP4 127.0.0.1\r\ns=-\r\n"},
    )
    assert response.status_code == 503


def test_health_is_public() -> None:
    response = client.get("/healthz")
    assert response.status_code == 200
    assert response.json()["status"] == "ok"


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
