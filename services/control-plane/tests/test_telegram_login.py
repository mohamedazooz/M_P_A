import hashlib
import hmac
import json
import time
from urllib.parse import urlencode

from fastapi.testclient import TestClient
from pydantic import SecretStr

from mpa_control_plane import main

BOT_TOKEN = "123456:telegram-test-token"


def _signed_init_data(user_id: int = 12345) -> str:
    fields = {
        "auth_date": str(int(time.time())),
        "query_id": "AAE-test-query",
        "user": json.dumps({"id": user_id, "first_name": "Owner"}, separators=(",", ":")),
    }
    data_check_string = "\n".join(f"{key}={value}" for key, value in sorted(fields.items()))
    secret_key = hmac.new(b"WebAppData", BOT_TOKEN.encode(), hashlib.sha256).digest()
    fields["hash"] = hmac.new(secret_key, data_check_string.encode(), hashlib.sha256).hexdigest()
    return urlencode(fields)


def test_telegram_mini_app_login_mints_owner_session(monkeypatch) -> None:
    settings = type("SettingsStub", (), {
        "telegram_bot_token": SecretStr(BOT_TOKEN),
        "telegram_allowed_users": "12345",
    })()
    monkeypatch.setattr(main, "get_settings", lambda: settings)
    client = TestClient(main.app, base_url="https://testserver")
    response = client.post(
        "/v1/auth/telegram",
        json={"init_data": _signed_init_data()},
    )
    assert response.status_code == 200
    assert response.json()["user_id"] == "owner"
    assert response.json()["auth_method"] == "telegram"
    assert "mpa_session" in client.cookies

    current = client.get("/v1/auth/me")
    assert current.status_code == 200
    assert current.json()["user_id"] == "owner"
    assert current.json()["csrf_token"]


def test_telegram_mini_app_login_rejects_non_allowlisted_user(monkeypatch) -> None:
    settings = type("SettingsStub", (), {
        "telegram_bot_token": SecretStr(BOT_TOKEN),
        "telegram_allowed_users": "11111",
    })()
    monkeypatch.setattr(main, "get_settings", lambda: settings)
    client = TestClient(main.app, base_url="https://testserver")
    response = client.post(
        "/v1/auth/telegram",
        json={"init_data": _signed_init_data()},
    )
    assert response.status_code == 401
