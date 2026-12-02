from argon2 import PasswordHasher
from fastapi.testclient import TestClient
from pydantic import SecretStr

from mpa_control_plane import main


def test_owner_login_csrf_and_logout(monkeypatch) -> None:
    settings = type(
        "SettingsStub",
        (),
        {
            "session_secret": SecretStr("test-session-secret-with-enough-entropy"),
            "owner_password_hash": SecretStr(PasswordHasher().hash("correct horse battery staple")),
            "environment": "development",
        },
    )()
    monkeypatch.setattr(main, "get_settings", lambda: settings)
    client = TestClient(main.app, base_url="https://testserver")

    denied = client.post("/v1/auth/login", json={"password": "wrong"})
    assert denied.status_code == 401

    login = client.post(
        "/v1/auth/login",
        json={"password": "correct horse battery staple"},
    )
    assert login.status_code == 200
    csrf = login.json()["csrf_token"]

    current = client.get("/v1/auth/me")
    assert current.status_code == 200
    assert current.json()["user_id"] == "owner"

    no_csrf = client.post("/v1/auth/logout")
    assert no_csrf.status_code == 401

    logout = client.post(
        "/v1/auth/logout",
        headers={"X-CSRF-Token": csrf},
    )
    assert logout.status_code == 200
    assert client.get("/v1/auth/me").status_code == 401
