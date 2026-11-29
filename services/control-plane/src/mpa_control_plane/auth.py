import secrets

from fastapi import Header, HTTPException, Request, status

from .config import get_settings


def _service_token_matches(authorization: str | None) -> bool:
    configured = get_settings().api_token.get_secret_value()
    if not configured:
        return False
    scheme, separator, supplied = (authorization or "").partition(" ")
    return bool(
        separator
        and scheme.lower() == "bearer"
        and secrets.compare_digest(supplied, configured)
    )


async def require_api_token(
    authorization: str | None = Header(default=None),
) -> str:
    configured = get_settings().api_token.get_secret_value()
    if not configured:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Service authentication is not configured",
        )
    if not _service_token_matches(authorization):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Missing or invalid bearer token",
            headers={"WWW-Authenticate": "Bearer"},
        )
    return "service"


async def require_authenticated_read(
    request: Request,
    authorization: str | None = Header(default=None),
) -> str:
    if _service_token_matches(authorization):
        return "service"
    if request.session.get("user_id") == "owner":
        return "owner"
    raise HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="Authentication required",
    )


async def require_authenticated_write(
    request: Request,
    authorization: str | None = Header(default=None),
    x_csrf_token: str | None = Header(default=None, alias="X-CSRF-Token"),
) -> str:
    if _service_token_matches(authorization):
        return "service"
    expected = request.session.get("csrf_token")
    if (
        request.session.get("user_id") == "owner"
        and isinstance(expected, str)
        and isinstance(x_csrf_token, str)
        and secrets.compare_digest(expected, x_csrf_token)
    ):
        return "owner"
    raise HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="Authenticated session and valid CSRF token required",
    )
