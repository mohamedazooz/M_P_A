import hashlib
import hmac
import json
from urllib.parse import urlencode

import pytest

from mpa_control_plane.telegram_auth import validate_telegram_init_data


BOT_TOKEN = "123456:telegram-test-token"
NOW = 1_800_000_000


def _init_data(*, user_id: int = 12345, auth_date: int = NOW, bot_token: str = BOT_TOKEN) -> str:
    fields = {
        "auth_date": str(auth_date),
        "query_id": "AAE-test-query",
        "user": json.dumps({"id": user_id, "first_name": "Owner"}, separators=(",", ":")),
    }
    data_check_string = "\n".join(f"{key}={value}" for key, value in sorted(fields.items()))
    secret_key = hmac.new(b"WebAppData", bot_token.encode(), hashlib.sha256).digest()
    fields["hash"] = hmac.new(secret_key, data_check_string.encode(), hashlib.sha256).hexdigest()
    return urlencode(fields)


def test_valid_telegram_init_data_returns_trusted_user() -> None:
    user = validate_telegram_init_data(
        _init_data(),
        BOT_TOKEN,
        "111,12345",
        now=NOW,
    )
    assert user["id"] == 12345
    assert user["first_name"] == "Owner"


def test_invalid_signature_is_rejected() -> None:
    payload = _init_data().replace("Owner", "Attacker")
    with pytest.raises(ValueError, match="signature"):
        validate_telegram_init_data(payload, BOT_TOKEN, "12345", now=NOW)


def test_stale_auth_date_is_rejected() -> None:
    with pytest.raises(ValueError, match="expired"):
        validate_telegram_init_data(
            _init_data(auth_date=NOW - 86_401),
            BOT_TOKEN,
            "12345",
            now=NOW,
        )


def test_future_auth_date_is_rejected() -> None:
    with pytest.raises(ValueError, match="future"):
        validate_telegram_init_data(
            _init_data(auth_date=NOW + 61),
            BOT_TOKEN,
            "12345",
            now=NOW,
        )


def test_non_allowlisted_user_is_rejected() -> None:
    with pytest.raises(ValueError, match="not allowlisted"):
        validate_telegram_init_data(
            _init_data(user_id=98765),
            BOT_TOKEN,
            "12345",
            now=NOW,
        )


def test_duplicate_fields_are_rejected() -> None:
    payload = _init_data() + "&auth_date=" + str(NOW)
    with pytest.raises(ValueError, match="Duplicate"):
        validate_telegram_init_data(payload, BOT_TOKEN, "12345", now=NOW)


def test_wrong_bot_token_is_rejected() -> None:
    with pytest.raises(ValueError, match="signature"):
        validate_telegram_init_data(
            _init_data(),
            "987654:another-test-token",
            "12345",
            now=NOW,
        )
