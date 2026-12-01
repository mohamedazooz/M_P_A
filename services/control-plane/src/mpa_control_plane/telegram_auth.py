from __future__ import annotations

import hashlib
import hmac
import json
import time
from urllib.parse import parse_qsl


def validate_telegram_init_data(
    init_data: str,
    bot_token: str,
    allowed_user_ids: str,
    *,
    now: int | None = None,
    max_age_seconds: int = 86_400,
) -> dict[str, object]:
    """Validate Telegram Mini App initData and return its trusted user object."""
    if not bot_token or not init_data or len(init_data) > 16_384:
        raise ValueError("Missing or oversized Telegram initialization data")

    try:
        pairs = parse_qsl(
            init_data,
            keep_blank_values=True,
            strict_parsing=True,
            max_num_fields=100,
        )
    except ValueError as exc:
        raise ValueError("Malformed Telegram initialization data") from exc

    values: dict[str, str] = {}
    for key, value in pairs:
        if key in values:
            raise ValueError("Duplicate Telegram initialization data field")
        values[key] = value

    received_hash = values.pop("hash", "")
    if len(received_hash) != 64:
        raise ValueError("Missing Telegram initialization hash")

    data_check_string = "\n".join(
        f"{key}={value}" for key, value in sorted(values.items())
    )
    secret_key = hmac.new(
        b"WebAppData",
        bot_token.encode("utf-8"),
        hashlib.sha256,
    ).digest()
    calculated_hash = hmac.new(
        secret_key,
        data_check_string.encode("utf-8"),
        hashlib.sha256,
    ).hexdigest()
    if not hmac.compare_digest(calculated_hash, received_hash.lower()):
        raise ValueError("Telegram initialization signature is invalid")

    try:
        auth_date = int(values["auth_date"])
        user = json.loads(values["user"])
    except (KeyError, TypeError, ValueError, json.JSONDecodeError) as exc:
        raise ValueError("Telegram initialization data is missing a valid user or auth_date") from exc

    current_time = int(time.time()) if now is None else now
    if auth_date > current_time + 60:
        raise ValueError("Telegram initialization data is from the future")
    if current_time - auth_date > max_age_seconds:
        raise ValueError("Telegram initialization data has expired")

    if not isinstance(user, dict):
        raise ValueError("Telegram user payload is invalid")
    user_id = user.get("id")
    if isinstance(user_id, bool) or not isinstance(user_id, int):
        raise ValueError("Telegram user ID is invalid")

    allowed: set[int] = set()
    for value in allowed_user_ids.split(","):
        value = value.strip()
        if value.isdigit():
            allowed.add(int(value))
    if user_id not in allowed:
        raise ValueError("Telegram user is not allowlisted")

    return user
