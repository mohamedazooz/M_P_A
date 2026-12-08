import pytest
from argon2 import PasswordHasher
from fastapi import HTTPException
from httpx import ASGITransport, AsyncClient
from pydantic import SecretStr
from types import SimpleNamespace

from mpa_control_plane import main
from mpa_control_plane.main import LoginRateLimiter


def _request_with_ip(ip: str):
    scope = {
        "type": "http",
        "client": (ip, 50000),
        "headers": [(b"host", b"test")],
        "query_string": b"",
        "method": "POST",
        "path": "/v1/auth/login",
    }
    from starlette.requests import Request

    return Request(scope)


def test_login_rate_limiter_blocks_after_limit_and_recovers():
    current = {"t": 0.0}
    limiter = LoginRateLimiter(max_attempts=2, window_seconds=300, clock=lambda: current["t"])

    limiter.check(_request_with_ip("10.0.0.1"))
    limiter.check(_request_with_ip("10.0.0.1"))
    with pytest.raises(HTTPException) as blocked:
        limiter.check(_request_with_ip("10.0.0.1"))
    assert blocked.value.status_code == 429
    assert int(blocked.value.headers["Retry-After"]) >= 1

    current["t"] += 301.0
    limiter.check(_request_with_ip("10.0.0.1"))


def test_login_rate_limiter_keys_clients_separately():
    limiter = LoginRateLimiter(max_attempts=1, window_seconds=300, clock=lambda: 0.0)
    limiter.check(_request_with_ip("10.0.0.1"))
    with pytest.raises(HTTPException):
        limiter.check(_request_with_ip("10.0.0.1"))
    limiter.check(_request_with_ip("10.0.0.2"))


def test_login_rate_limiter_prefers_forwarded_for():
    limiter = LoginRateLimiter(max_attempts=1, window_seconds=300, clock=lambda: 0.0)
    scope = {
        "type": "http",
        "client": ("203.0.113.9", 50000),
        "headers": [(b"x-forwarded-for", b"198.51.100.7, 203.0.113.9")],
        "query_string": b"",
        "method": "POST",
        "path": "/v1/auth/login",
    }
    from starlette.requests import Request

    request = Request(scope)
    limiter.check(request)
    with pytest.raises(HTTPException):
        limiter.check(request)
    limiter.check(_request_with_ip("198.51.100.8"))


@pytest.mark.asyncio
async def test_login_endpoint_returns_429_after_repeated_attempts(monkeypatch):
    password_hash = PasswordHasher().hash("correct-horse-battery")
    monkeypatch.setattr(
        main,
        "get_settings",
        lambda: SimpleNamespace(
            owner_password_hash=SecretStr(password_hash),
            session_secret=SecretStr("synthetic-session-secret"),
        ),
    )
    main.login_rate_limiter._attempts.clear()

    transport = ASGITransport(app=main.app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        for _ in range(10):
            response = await client.post(
                "/v1/auth/login",
                json={"password": "wrong-password"},
            )
            assert response.status_code in {401, 429}
        blocked = await client.post("/v1/auth/login", json={"password": "correct-horse-battery"})
        assert blocked.status_code == 429
        assert "retry-after" in blocked.headers

    main.login_rate_limiter._attempts.clear()
