from mpa_control_plane.config import get_settings


def test_settings_read_prefixed_and_provider_environment(monkeypatch) -> None:
    monkeypatch.setenv("MPA_API_TOKEN", "owner-token")
    monkeypatch.setenv("OPENAI_API_KEY", "server-provider-key")
    monkeypatch.setenv("OPENAI_LIVE_MODEL", "gpt-live-test")
    monkeypatch.setenv("OPENAI_LIVE_VOICE", "yomna-test")
    get_settings.cache_clear()
    settings = get_settings()
    assert settings.api_token.get_secret_value() == "owner-token"
    assert settings.openai_api_key.get_secret_value() == "server-provider-key"
    assert settings.live_model == "gpt-live-test"
    assert settings.live_voice == "yomna-test"
    get_settings.cache_clear()
