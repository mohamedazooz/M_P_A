from fastapi import FastAPI

from mpa_control_plane.observability import configure_observability


def test_langsmith_tracing_is_disabled_by_default(monkeypatch) -> None:
    monkeypatch.delenv("MPA_TRACING_ENABLED", raising=False)
    monkeypatch.delenv("LANGSMITH_API_KEY", raising=False)
    app = FastAPI()

    assert configure_observability(app, "test-control-plane") is None
    assert app.user_middleware == []


def test_langsmith_rejects_untrusted_endpoint(monkeypatch) -> None:
    monkeypatch.setenv("MPA_TRACING_ENABLED", "true")
    monkeypatch.setenv("LANGSMITH_API_KEY", "synthetic-test-key")
    monkeypatch.setenv("LANGSMITH_ENDPOINT", "https://collector.example.invalid")
    app = FastAPI()

    assert configure_observability(app, "test-control-plane") is None
    assert app.user_middleware == []
