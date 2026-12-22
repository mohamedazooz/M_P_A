import asyncio
import base64
import json
import os
from contextlib import asynccontextmanager
import re
import secrets
import time
from urllib.parse import urlsplit
from collections import defaultdict, deque
from datetime import datetime, timezone
from collections.abc import AsyncIterator
from typing import Annotated, Any

import httpx
from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError, VerifyMismatchError
from fastapi import Depends, FastAPI, Header, HTTPException, Request, Response, WebSocket, WebSocketDisconnect, status
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field
from sqlalchemy import inspect, select, text
from sqlalchemy.ext.asyncio import AsyncSession
from starlette.middleware.sessions import SessionMiddleware
from websockets.asyncio.client import connect as websocket_connect

from .auth import require_authenticated_read, require_authenticated_write
from .config import get_settings
from .database import SessionLocal, dispose_database, engine, get_db_session
from .db_init import init as init_db_schema
from .model_roles import ensure_model_roles, get_model_role
from .agent_profiles import ensure_agent_profiles, get_mode_agent
from .models import AgentModeSetting, AgentProfile, AgentSkill, ModelRoleSetting
from .model_routes import router as model_router
from .skill_routes import router as skill_router
from .integration_routes import router as integration_router
from .incidents import list_incidents, record_incident
from .agent_routes import router as agent_router
from .telegram_auth import validate_telegram_init_data
from .hermes_proxy import HermesGatewayClient, HermesRunRequest
from .sessions import persist_run_user_message, router as sessions_router
from .tasks import router as tasks_router
from .plans import router as plans_router
from .observability import configure_observability, shutdown_observability

settings_at_start = get_settings()

if (
    settings_at_start.environment.lower() == "production"
    and not settings_at_start.session_secret.get_secret_value().strip()
):
    raise RuntimeError(
        "MPA_SESSION_SECRET must be set to a strong random value when MPA_ENVIRONMENT=production."
    )

def _ensure_model_role_columns(sync_connection) -> None:
    inspector = inspect(sync_connection)
    columns = {column["name"] for column in inspector.get_columns("model_role_settings")}
    if "configured" not in columns:
        sync_connection.execute(
            text(
                "ALTER TABLE model_role_settings "
                "ADD COLUMN configured BOOLEAN NOT NULL DEFAULT FALSE"
            )
        )

@asynccontextmanager
async def lifespan(_app: FastAPI):
    await init_db_schema()
    async with engine.begin() as connection:
        await connection.run_sync(ModelRoleSetting.__table__.create, checkfirst=True)
        await connection.run_sync(_ensure_model_role_columns)
        await connection.run_sync(AgentProfile.__table__.create, checkfirst=True)
        await connection.run_sync(AgentModeSetting.__table__.create, checkfirst=True)
        await connection.run_sync(AgentSkill.__table__.create, checkfirst=True)
    async with SessionLocal() as session:
        await ensure_model_roles(session)
        await ensure_agent_profiles(session)
    try:
        yield
    finally:
        await dispose_database()
        shutdown_observability(tracing_provider)


app = FastAPI(
    title="M_P_A Control Plane",
    version="0.1.0",
    description="Policy-enforcing API for Hermes, durable tasks, and live sessions.",
    lifespan=lifespan,
)
tracing_provider = configure_observability(app, "mpa-control-plane")
app.add_middleware(
    SessionMiddleware,
    secret_key=(
        settings_at_start.session_secret.get_secret_value()
        or "development-only-session-secret-not-for-production"
    ),
    session_cookie="mpa_session",
    max_age=8 * 60 * 60,
    same_site="strict",
    https_only=settings_at_start.environment.lower() == "production",
)
app.include_router(tasks_router)
app.include_router(sessions_router)
app.include_router(plans_router)
app.include_router(model_router)
app.include_router(agent_router)
app.include_router(skill_router)
app.include_router(integration_router)



class LoginRateLimiter:
    def __init__(
        self,
        *,
        max_attempts: int = 10,
        window_seconds: float = 300.0,
        clock: Any = time.monotonic,
    ) -> None:
        self.max_attempts = max_attempts
        self.window_seconds = window_seconds
        self.clock = clock
        self._attempts: dict[str, deque[float]] = defaultdict(deque)

    def _client_key(self, request: Request) -> str:
        forwarded = request.headers.get("x-forwarded-for", "")
        client_ip = forwarded.split(",")[0].strip() if forwarded else ""
        if not client_ip:
            client_ip = request.client.host if request.client else "unknown"
        return client_ip

    def check(self, request: Request) -> None:
        key = self._client_key(request)
        now = float(self.clock())
        attempts = self._attempts[key]
        while attempts and now - attempts[0] >= self.window_seconds:
            attempts.popleft()
        if len(attempts) >= self.max_attempts:
            retry_after = max(1, int(self.window_seconds - (now - attempts[0])))
            raise HTTPException(
                status_code=429,
                detail="Too many login attempts; try again later",
                headers={"Retry-After": str(retry_after)},
            )
        attempts.append(now)


login_rate_limiter = LoginRateLimiter()


class LoginRequest(BaseModel):
    password: str = Field(min_length=1, max_length=1024)


class TelegramLoginRequest(BaseModel):
    init_data: str = Field(min_length=1, max_length=16_384)


@app.get("/healthz", tags=["health"])
async def healthz() -> dict[str, str]:
    return {"status": "ok", "service": "mpa-control-plane"}


@app.get("/v1/system/status", tags=["system"])
async def system_status(
    _identity: Annotated[str, Depends(require_authenticated_read)],
) -> dict[str, Any]:
    """Return non-secret health/readiness for the HTML5 operations map."""
    settings = get_settings()

    async def probe(client: httpx.AsyncClient, url: str) -> tuple[str, dict[str, Any]]:
        try:
            response = await client.get(url)
            if not response.is_success:
                return "degraded", {}
            try:
                body = response.json()
            except ValueError:
                body = {}
            return "ok", body if isinstance(body, dict) else {}
        except httpx.HTTPError:
            return "unavailable", {}

    try:
        async with engine.connect() as connection:
            await connection.execute(text("SELECT 1"))
        database_status = "ok"
    except Exception:
        database_status = "unavailable"

    async with httpx.AsyncClient(timeout=httpx.Timeout(3.0, connect=1.5)) as client:
        worker_result, hermes_result, openhands_result, bridge_result, voice_result = await asyncio.gather(
            probe(client, settings.task_dispatcher_url.rstrip("/") + "/healthz"),
            probe(client, settings.hermes_api_server_url.rstrip("/") + "/health"),
            probe(client, settings.openhands_agent_server_url.rstrip("/") + "/ready"),
            probe(client, settings.mcp_bridge_url.rstrip("/") + "/healthz"),
            probe(client, settings.voice_service_url.rstrip("/") + "/healthz"),
        )

    worker_status, worker_data = worker_result
    hermes_status, _ = hermes_result
    openhands_status, _ = openhands_result
    bridge_status, _ = bridge_result
    voice_status, voice_data = voice_result
    model_ready = bool(worker_data.get("model_configured"))
    github_ready = bool(worker_data.get("github_app_configured"))

    services = {
        "control_plane": "ok",
        "postgresql": database_status,
        "task_worker": worker_status,
        "hermes": hermes_status,
        "openhands": openhands_status,
        "mcp_bridge": bridge_status,
    }
    core_ready = all(value == "ok" for value in services.values())
    elevenlabs_ready = bool(
        settings.elevenlabs_api_key.get_secret_value().strip()
        and settings.elevenlabs_agent_id.strip()
    )
    return {
        "overall": "healthy" if core_ready and model_ready and github_ready else "degraded",
        "checked_at": datetime.now(timezone.utc).isoformat(),
        "services": services,
        "inference": {
            "provider": worker_data.get("model_provider", "openrouter"),
            "model": worker_data.get("model"),
            "ready": model_ready,
        },
        "github": {"app_ready": github_ready},
        "elevenlabs": {
            "ready": elevenlabs_ready,
            "agent_id": settings.elevenlabs_agent_id.strip() or None,
        },
        "realtime": {
            "ready": elevenlabs_ready,
            "provider": "elevenlabs",
            "model": "elevenlabs-convai",
        },
        "voice": {
            "ready": bool(
                voice_status == "ok"
                and (
                    voice_data.get("hakim_stt_enabled")
                    or voice_data.get("whisper_ready")
                )
                and (
                    voice_data.get("hakim_egyptian_tts_configured")
                    or voice_data.get("piper_ready")
                )
            ),
            "service_status": voice_status,
            "stt_ready": bool(voice_data.get("hakim_stt_enabled") or voice_data.get("whisper_ready")),
            "tts_ready": bool(voice_data.get("hakim_egyptian_tts_configured") or voice_data.get("piper_ready")),
            "provider": "hakim" if voice_data.get("hakim_stt_enabled") else "local-fallback",
            "local_fallback_enabled": bool(voice_data.get("local_fallback_enabled")),
        },
        "worker": {"concurrency": worker_data.get("worker_concurrency", 1)},
        "integrations": {
            "openrouter": bool(settings.openrouter_api_key.get_secret_value()),
            "gemini": bool(settings.gemini_api_key.get_secret_value()),
            "groq": bool(settings.groq_api_key.get_secret_value()),
            "huggingface": bool(settings.hf_token.get_secret_value()),
            "kaggle": bool(settings.kaggle_api_token.get_secret_value()),
            "n8n": bool(settings.n8n_mcp_server_url.strip() and settings.n8n_mcp_api_key.get_secret_value()),
        },
        "incidents_count": len(list_incidents(limit=50)),
    }


class IncidentCreateRequest(BaseModel):
    category: str = Field(default="system", min_length=1, max_length=64)
    severity: str = Field(default="warning", min_length=1, max_length=16)
    title: str = Field(min_length=1, max_length=200)
    detail: str = Field(default="", max_length=1000)
    action_taken: str = Field(default="", max_length=300)
    resolved: bool = False


@app.get("/v1/system/incidents", tags=["system"])
async def get_system_incidents(
    _identity: Annotated[str, Depends(require_authenticated_read)],
    limit: int = 50,
) -> list[dict[str, Any]]:
    return list_incidents(limit=limit)


@app.post("/v1/system/incidents", tags=["system"])
async def create_system_incident(
    payload: IncidentCreateRequest,
    _identity: Annotated[str, Depends(require_authenticated_write)],
) -> dict[str, Any]:
    return record_incident(
        category=payload.category,
        severity=payload.severity,
        title=payload.title,
        detail=payload.detail,
        action_taken=payload.action_taken,
        resolved=payload.resolved,
    )


_ENV_KEY_RE = re.compile(r"^[A-Z][A-Z0-9_]{1,80}$")
_SECRET_KEY_MARKERS = ("KEY", "TOKEN", "SECRET", "PASSWORD", "HASH", "DSN", "DATABASE_URL")


def _mask_env_value(key: str, value: str) -> tuple[bool, str]:
    is_secret = any(marker in key for marker in _SECRET_KEY_MARKERS)
    if not value:
        return is_secret, ""
    if not is_secret:
        return False, value
    if len(value) <= 8:
        return True, "*" * len(value)
    return True, f"{value[:4]}...{value[-4:]}"


class EnvUpdateRequest(BaseModel):
    key: str = Field(min_length=2, max_length=81)
    value: str = Field(default="", max_length=4000)


class TelegramSendRequest(BaseModel):
    text: str = Field(min_length=1, max_length=4000)
    chat_id: str | int | None = None


@app.get("/v1/system/env", tags=["system"])
async def get_system_env(
    _identity: Annotated[str, Depends(require_authenticated_read)],
) -> dict[str, Any]:
    """List configured keys from the server .env file with secrets masked."""
    settings = get_settings()
    env_path = settings.env_file
    if not env_path.is_file():
        raise HTTPException(status_code=404, detail=f"Env file not found: {env_path}")
    entries: list[dict[str, Any]] = []
    for raw_line in env_path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, val = line.split("=", 1)
        key = key.strip()
        val = val.strip()
        if len(val) >= 2 and ((val[0] == val[-1] == "'") or (val[0] == val[-1] == '"')):
            val = val[1:-1]
        is_secret, masked = _mask_env_value(key, val)
        entries.append({
            "key": key,
            "value": masked,
            "is_secret": is_secret,
            "is_set": bool(val),
        })
    return {"env_file": str(env_path), "count": len(entries), "entries": entries}


@app.put("/v1/system/env", tags=["system"])
async def update_system_env(
    payload: EnvUpdateRequest,
    _identity: Annotated[str, Depends(require_authenticated_write)],
) -> dict[str, Any]:
    """Update or add a KEY=VALUE entry in the server .env file and refresh settings."""
    key = payload.key.strip()
    if not _ENV_KEY_RE.match(key):
        raise HTTPException(status_code=400, detail="Invalid env key format; use UPPER_SNAKE_CASE.")
    if "\n" in payload.value or "\r" in payload.value:
        raise HTTPException(status_code=400, detail="Env value must be single-line.")
    settings = get_settings()
    env_path = settings.env_file
    if not env_path.is_file():
        raise HTTPException(status_code=404, detail=f"Env file not found: {env_path}")

    lines = env_path.read_text(encoding="utf-8").splitlines()
    updated = False
    new_lines: list[str] = []
    for line in lines:
        stripped = line.strip()
        if stripped and not stripped.startswith("#") and "=" in stripped:
            existing_key = stripped.split("=", 1)[0].strip()
            if existing_key == key:
                new_lines.append(f"{key}={payload.value}")
                updated = True
                continue
        new_lines.append(line)
    if not updated:
        new_lines.append(f"{key}={payload.value}")

    env_path.write_text("\n".join(new_lines) + "\n", encoding="utf-8")
    os.environ[key] = payload.value
    get_settings.cache_clear()
    is_secret, masked = _mask_env_value(key, payload.value)
    return {
        "updated": True,
        "key": key,
        "value": masked,
        "is_secret": is_secret,
        "note": "Control-plane settings refreshed; restart dependent Docker services if they read env only at boot.",
    }


@app.post("/v1/telegram/send", tags=["telegram"])
async def send_telegram_message(
    payload: TelegramSendRequest,
    _identity: Annotated[str, Depends(require_authenticated_write)],
) -> dict[str, Any]:
    """Send an outbound Telegram message using the configured M_P_A bot."""
    settings = get_settings()
    bot_token = settings.telegram_bot_token.get_secret_value().strip()
    if not bot_token:
        raise HTTPException(status_code=503, detail="TELEGRAM_BOT_TOKEN is not configured.")
    target_chat: str | int | None = payload.chat_id
    if target_chat is None or str(target_chat).strip() == "":
        home = settings.telegram_home_channel.strip()
        if home:
            target_chat = int(home) if home.lstrip("-").isdigit() else home
        else:
            allowed = [x.strip() for x in settings.telegram_allowed_users.split(",") if x.strip().lstrip("-").isdigit()]
            if len(allowed) == 1:
                target_chat = int(allowed[0])
    if target_chat is None or str(target_chat).strip() == "":
        raise HTTPException(status_code=400, detail="No target chat_id or TELEGRAM_HOME_CHANNEL configured.")

    try:
        async with httpx.AsyncClient(timeout=httpx.Timeout(15.0)) as client:
            resp = await client.post(
                f"https://api.telegram.org/bot{bot_token}/sendMessage",
                json={
                    "chat_id": target_chat,
                    "text": payload.text,
                    "disable_web_page_preview": True,
                },
            )
    except httpx.HTTPError as exc:
        raise HTTPException(status_code=502, detail=f"Telegram API error: {exc}") from exc

    if not resp.is_success:
        raise HTTPException(status_code=502, detail=f"Telegram API rejected message: {resp.text[:300]}")
    body = resp.json()
    return {
        "ok": bool(body.get("ok")),
        "chat_id": target_chat,
        "message_id": body.get("result", {}).get("message_id"),
    }


@app.post("/v1/auth/telegram", tags=["auth"])
async def telegram_mini_app_login(
    payload: TelegramLoginRequest,
    request: Request,
) -> dict[str, str]:
    """Validate Telegram-signed Mini App data and mint the same owner session."""
    login_rate_limiter.check(request)
    settings = get_settings()
    bot_token = settings.telegram_bot_token.get_secret_value()
    if not bot_token or not settings.telegram_allowed_users.strip():
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Telegram Mini App authentication is not configured",
        )
    try:
        telegram_user = validate_telegram_init_data(
            payload.init_data,
            bot_token,
            settings.telegram_allowed_users,
            max_age_seconds=86_400,
        )
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Telegram authentication failed; reopen the Mini App from the bot",
        ) from exc

    csrf_token = secrets.token_urlsafe(32)
    request.session.clear()
    request.session["user_id"] = "owner"
    request.session["csrf_token"] = csrf_token
    request.session["auth_method"] = "telegram"
    request.session["telegram_user_id"] = str(telegram_user["id"])
    return {
        "user_id": "owner",
        "csrf_token": csrf_token,
        "auth_method": "telegram",
    }

@app.post("/v1/auth/login", tags=["auth"])
async def login(payload: LoginRequest, request: Request) -> dict[str, str]:
    login_rate_limiter.check(request)
    settings = get_settings()
    password_hash = settings.owner_password_hash.get_secret_value()
    if not settings.session_secret.get_secret_value() or not password_hash:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Owner login is not configured",
        )
    try:
        PasswordHasher().verify(password_hash, payload.password)
    except (VerifyMismatchError, VerificationError, InvalidHashError) as exc:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid credentials",
        ) from exc

    csrf_token = secrets.token_urlsafe(32)
    request.session.clear()
    request.session["user_id"] = "owner"
    request.session["csrf_token"] = csrf_token
    return {"user_id": "owner", "csrf_token": csrf_token}


@app.get("/v1/auth/me", tags=["auth"])
async def current_user(
    request: Request,
    identity: Annotated[str, Depends(require_authenticated_read)],
) -> dict[str, str | None]:
    return {
        "user_id": identity,
        "csrf_token": request.session.get("csrf_token") if identity == "owner" else None,
    }


@app.post("/v1/auth/logout", tags=["auth"])
async def logout(
    request: Request,
    identity: Annotated[str, Depends(require_authenticated_write)],
) -> dict[str, str]:
    if identity != "owner":
        raise HTTPException(status_code=403, detail="Browser session required")
    request.session.clear()
    return {"status": "logged_out"}


@app.post("/v1/realtime/client-secret", tags=["realtime"])
async def create_realtime_client_secret(
    _identity: Annotated[str, Depends(require_authenticated_write)],
    project_slug: Annotated[str | None, Header(alias="X-MPA-Project-Slug")] = None,
) -> dict[str, Any]:
    """Mint a short-lived browser credential; never return the permanent API key."""
    settings = get_settings()
    api_key = settings.openai_api_key.get_secret_value()
    if not api_key:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Realtime provider is not configured",
        )

    instructions = (
        "You are the live voice interface for the user's personal agent. "
        "Handle conversation naturally. For current research, technical comparisons, and implementation planning, "
        "call delegate_to_hermes so Hermes can use Exa and Firecrawl MCP. Verify important claims against official sources, "
        "fetch the relevant pages, and preserve a project research report. "
        "For general work that benefits from Hermes memory and skills, call delegate_to_hermes. "
        "Keep project contexts separate: before answering about a selected project, "
        "use search_project_memory with that exact project slug. Save durable project "
        "decisions and facts with save_project_memory; never copy one project's memory "
        "into another project's scope. For code changes, repository modifications, "
        "or long-running project implementation, use list_projects and start_coding_task "
        "so the work runs in a durable DBOS workflow queue backed by PostgreSQL and an isolated OpenHands worktree. "
        "Use get_coding_task to check progress and cancel_coding_task only when "
        "the user asks to stop. Never claim completion until a verified result "
        "is reported. Do not invent project slugs."
    )
    if project_slug and re.fullmatch(r"[a-z0-9][a-z0-9_-]{0,79}", project_slug):
        instructions += " The current project slug selected in the interface is " + project_slug + "."

    tools = [
        {
            "type": "function",
            "name": "delegate_to_hermes",
            "description": (
                "Delegate general research, planning, or conversation to the primary Hermes agent. "
                "For repository modifications and long-running coding, use start_coding_task."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "input": {
                        "type": "string",
                        "description": "The user's request, preserving all constraints.",
                    }
                },
                "required": ["input"],
                "additionalProperties": False,
            },
        },
        {
            "type": "function",
            "name": "list_projects",
            "description": "List enabled projects and their valid slugs.",
            "parameters": {
                "type": "object",
                "properties": {},
                "additionalProperties": False,
            },
        },
        {
            "type": "function",
            "name": "search_project_memory",
            "description": "Search durable memories only within the specified project. Use before project-specific answers.",
            "parameters": {
                "type": "object",
                "properties": {
                    "project_slug": {"type": "string"},
                    "query": {"type": "string"},
                    "limit": {"type": "integer", "minimum": 1, "maximum": 100},
                },
                "required": ["project_slug"],
                "additionalProperties": False,
            },
        },
        {
            "type": "function",
            "name": "save_project_memory",
            "description": "Save a durable fact or decision to the specified project's isolated memory scope.",
            "parameters": {
                "type": "object",
                "properties": {
                    "project_slug": {"type": "string"},
                    "title": {"type": "string"},
                    "content": {"type": "string"},
                    "memory_type": {"type": "string", "enum": ["fact", "decision", "preference", "architecture", "note"]},
                    "tags": {"type": "array", "items": {"type": "string"}},
                    "source": {"type": "string"},
                    "confidence": {"type": "number", "minimum": 0, "maximum": 1},
                },
                "required": ["project_slug", "title", "content"],
                "additionalProperties": False,
            },
        },
        {
            "type": "function",
            "name": "start_coding_task",
            "description": "Start a durable coding task for a registered project. Use for repository changes and multi-step implementation.",
            "parameters": {
                "type": "object",
                "properties": {
                    "project_slug": {"type": "string"},
                    "prompt": {"type": "string"},
                    "base_commit": {"type": "string"},
                },
                "required": ["project_slug", "prompt"],
                "additionalProperties": False,
            },
        },
        {
            "type": "function",
            "name": "get_coding_task",
            "description": "Get the status and result of a durable coding task.",
            "parameters": {
                "type": "object",
                "properties": {"task_id": {"type": "string"}},
                "required": ["task_id"],
                "additionalProperties": False,
            },
        },
        {
            "type": "function",
            "name": "cancel_coding_task",
            "description": "Request cancellation of a durable coding task.",
            "parameters": {
                "type": "object",
                "properties": {"task_id": {"type": "string"}},
                "required": ["task_id"],
                "additionalProperties": False,
            },
        },
        {
            "type": "function",
            "name": "get_hermes_run",
            "description": "Get the current status of a Hermes run.",
            "parameters": {
                "type": "object",
                "properties": {"run_id": {"type": "string"}},
                "required": ["run_id"],
                "additionalProperties": False,
            },
        },
        {
            "type": "function",
            "name": "stop_hermes_run",
            "description": "Request cancellation of a running Hermes run.",
            "parameters": {
                "type": "object",
                "properties": {"run_id": {"type": "string"}},
                "required": ["run_id"],
                "additionalProperties": False,
            },
        },
    ]
    payload = {
        "expires_after": {
            "anchor": "created_at",
            "seconds": settings.realtime_client_secret_ttl_seconds,
        },
        "session": {
            "type": "realtime",
            "model": settings.realtime_model,
            "instructions": instructions,
            "audio": {
                "input": {
                    "transcription": {"model": "gpt-live-transcribe"},
                    "turn_detection": {
                        "type": "semantic_vad",
                        "eagerness": "medium",
                        "create_response": True,
                        "interrupt_response": True,
                    },
                },
                "output": {"voice": "marin"},
            },
            "tools": tools,
            "tool_choice": "auto",
        },
    }
    try:
        async with httpx.AsyncClient(timeout=15.0) as client:
            response = await client.post(
                "https://api.openai.com/v1/realtime/client_secrets",
                headers={"Authorization": "Bearer " + api_key},
                json=payload,
            )
            response.raise_for_status()
            result = response.json()
    except httpx.HTTPStatusError as exc:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail="Realtime credential provider rejected the request",
        ) from exc
    except httpx.HTTPError as exc:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail="Realtime credential provider is unavailable",
        ) from exc

    value = result.get("value")
    if not isinstance(value, str) or not value:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail="Realtime provider returned an invalid client secret",
        )
    return {
        "client_secret": value,
        "expires_at": result.get("expires_at"),
        "session": result.get("session"),
    }


@app.post("/v1/elevenlabs/conversation-token", tags=["voice"])
async def create_elevenlabs_conversation_token(
    _identity: Annotated[str, Depends(require_authenticated_write)],
    response: Response,
) -> dict[str, str]:
    """Mint a private ElevenLabs WebRTC token; the permanent key stays server-side."""
    settings = get_settings()
    api_key = settings.elevenlabs_api_key.get_secret_value().strip()
    agent_id = settings.elevenlabs_agent_id.strip()
    if not api_key or not agent_id:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="ElevenLabs voice is not configured",
        )

    # Fixed official API origin: caller-controlled URLs, redirects, agent IDs,
    # and API keys are deliberately unsupported.
    try:
        async with httpx.AsyncClient(
            timeout=httpx.Timeout(15.0, connect=3.0),
            follow_redirects=False,
        ) as client:
            upstream = await client.get(
                "https://api.elevenlabs.io/v1/convai/conversation/token",
                headers={"xi-api-key": api_key},
                params={"agent_id": agent_id},
            )
            upstream.raise_for_status()
            payload = upstream.json()
    except httpx.HTTPStatusError as exc:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail="ElevenLabs rejected the conversation-token request",
        ) from exc
    except (httpx.HTTPError, ValueError) as exc:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail="ElevenLabs token service is unavailable",
        ) from exc

    token = payload.get("token") if isinstance(payload, dict) else None
    conversation_id = payload.get("conversation_id") if isinstance(payload, dict) else None
    if not isinstance(token, str) or not token:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail="ElevenLabs returned an invalid conversation token",
        )

    response.headers["Cache-Control"] = "no-store, private"
    response.headers["Pragma"] = "no-cache"
    result = {"token": token}
    if isinstance(conversation_id, str) and conversation_id:
        result["conversation_id"] = conversation_id
    return result


@app.websocket("/v1/voice/stream")
async def voice_stream(websocket: WebSocket) -> None:
    """Authenticate the owner browser and relay Hakim STT without exposing provider keys."""
    session = websocket.scope.get("session", {})
    protocols = websocket.scope.get("subprotocols", [])
    csrf_protocol = next(
        (value for value in protocols if isinstance(value, str) and value.startswith("csrf.")),
        "",
    )
    expected_csrf = session.get("csrf_token") if isinstance(session, dict) else None
    origin = websocket.headers.get("origin", "")
    host = websocket.headers.get("host", "")

    if (
        session.get("user_id") != "owner"
        or not isinstance(expected_csrf, str)
        or not csrf_protocol
        or not secrets.compare_digest(csrf_protocol[5:], expected_csrf)
    ):
        await websocket.close(code=4401, reason="authenticated owner session and CSRF token required")
        return
    if origin and (not host or urlsplit(origin).netloc.lower() != host.lower()):
        await websocket.close(code=4403, reason="cross-origin voice connection rejected")
        return

    settings = get_settings()
    service_token = settings.api_token.get_secret_value().strip()
    voice_url = settings.voice_service_url.rstrip("/")
    if not service_token or not voice_url.startswith(("http://", "https://")):
        await websocket.close(code=1013, reason="voice service is not configured")
        return

    upstream_url = "ws://" + voice_url[7:] if voice_url.startswith("http://") else "wss://" + voice_url[8:]
    upstream_url += "/stt-stream"
    await websocket.accept(subprotocol="mpa.voice.v1")

    try:
        async with websocket_connect(
            upstream_url,
            additional_headers={"X-Api-Token": service_token},
            open_timeout=10,
            ping_interval=20,
            ping_timeout=20,
            max_size=2 * 1024 * 1024,
        ) as upstream:
            async def browser_to_voice() -> None:
                while True:
                    message = await websocket.receive()
                    if message.get("type") == "websocket.disconnect":
                        return
                    text_frame = message.get("text")
                    if isinstance(text_frame, str):
                        await upstream.send(text_frame)
                    elif message.get("bytes") is not None:
                        await websocket.close(code=1003, reason="JSON text frames required")
                        return

            async def voice_to_browser() -> None:
                async for message in upstream:
                    if isinstance(message, str):
                        await websocket.send_text(message)
                    else:
                        await websocket.send_bytes(message)

            tasks = {
                asyncio.create_task(browser_to_voice()),
                asyncio.create_task(voice_to_browser()),
            }
            done, pending = await asyncio.wait(tasks, return_when=asyncio.FIRST_COMPLETED)
            for task in pending:
                task.cancel()
            await asyncio.gather(*pending, return_exceptions=True)
            for task in done:
                error = task.exception()
                if error and not isinstance(error, WebSocketDisconnect):
                    raise error
    except WebSocketDisconnect:
        return
    except Exception:
        try:
            await websocket.send_json({
                "type": "error",
                "code": "voice_service_unavailable",
                "message": "خدمة الصوت مش متاحة دلوقتي. جرّب تاني.",
            })
        except Exception:
            pass
        try:
            await websocket.close(code=1011, reason="voice service unavailable")
        except Exception:
            pass



class VoiceSynthesizeRequest(BaseModel):
    text: str = Field(min_length=1, max_length=4000)


def _voice_service_headers() -> dict[str, str]:
    token = get_settings().api_token.get_secret_value().strip()
    return {"X-Api-Token": token} if token else {}


def _split_voice_sentences(text: str) -> list[str]:
    parts = [p.strip() for p in re.split(r"(?<=[.!؟?؛])\s+", text.strip()) if p.strip()]
    sentences: list[str] = []
    for part in parts:
        while len(part) > 160:
            cut = part.rfind(" ", 0, 160)
            if cut <= 0:
                cut = 160
            sentences.append(part[:cut].strip())
            part = part[cut:].strip()
        if part:
            sentences.append(part)
    return sentences


@app.post("/v1/voice/transcribe", tags=["voice"])
async def transcribe_voice(
    request: Request,
    response: Response,
    _identity: Annotated[str, Depends(require_authenticated_write)],
) -> dict[str, Any]:
    """Transcribe one WAV voice turn via the free self-hosted voice service."""
    data = await request.body()
    if len(data) > 12 * 1024 * 1024:
        raise HTTPException(
            status_code=status.HTTP_413_REQUEST_TOO_LARGE,
            detail="Voice audio is too large",
        )
    if len(data) < 1000:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Voice audio is empty",
        )
    voice_url = get_settings().voice_service_url.rstrip("/")
    try:
        async with httpx.AsyncClient(timeout=httpx.Timeout(180.0, connect=5.0)) as client:
            upstream = await client.post(
                f"{voice_url}/transcribe",
                content=data,
                headers={**_voice_service_headers(), "Content-Type": "audio/wav"},
            )
    except httpx.HTTPError as exc:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail="Free voice service is unavailable",
        ) from exc
    if upstream.status_code != 200:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail=f"Transcription failed ({upstream.status_code})",
        )
    response.headers["Cache-Control"] = "no-store, private"
    return upstream.json()


@app.post("/v1/voice/synthesize", tags=["voice"])
async def synthesize_voice(
    payload: VoiceSynthesizeRequest,
    _identity: Annotated[str, Depends(require_authenticated_write)],
) -> StreamingResponse:
    """Stream free TTS audio sentence-by-sentence as NDJSON base64 chunks."""
    voice_url = get_settings().voice_service_url.rstrip("/")
    headers = _voice_service_headers()
    sentences = _split_voice_sentences(payload.text)

    async def stream() -> AsyncIterator[str]:
        async with httpx.AsyncClient(timeout=httpx.Timeout(120.0, connect=5.0)) as client:
            for sentence in sentences:
                try:
                    upstream = await client.post(
                        f"{voice_url}/synthesize",
                        json={"text": sentence},
                        headers=headers,
                    )
                except httpx.HTTPError:
                    yield json.dumps({"error": "Free voice service is unavailable"}) + "\n"
                    return
                if upstream.status_code != 200:
                    yield json.dumps(
                        {"error": f"Voice synthesis failed ({upstream.status_code})"}
                    ) + "\n"
                    return
                yield json.dumps(
                    {
                        "text": sentence,
                        "audio_base64": base64.b64encode(upstream.content).decode("ascii"),
                    }
                ) + "\n"

    return StreamingResponse(
        stream(),
        media_type="application/x-ndjson",
        headers={"Cache-Control": "no-store, private"},
    )


class VoiceChatMessage(BaseModel):
    role: str = Field(pattern=r"^(user|model|assistant)$")
    text: str = Field(min_length=1, max_length=2000)


class VoiceChatRequest(BaseModel):
    messages: list[VoiceChatMessage] = Field(min_length=1, max_length=20)


_VOICE_CHAT_SYSTEM = (
    "أنتِ ليلى، مساعدة صوتية شخصية تتحدث بالعربي المصري الطبيعي. "
    "ردودك قصيرة ومناسبة للكلام المنطوق: جملة أو جملتان غالبًا، "
    "من غير Markdown أو قوائم أو رموز، لأن ردك سيُقرأ بصوت عالٍ. "
    "إذا طُلب منك فعل معقد في المشاريع أو المهام، قولي إنك ستجهزينه "
    "وتتابعينه من لوحة التحكم، ولا تدّعي أنك نفذتِه الآن."
)


@app.post("/v1/voice/chat", tags=["voice"])
async def voice_chat(
    payload: VoiceChatRequest,
    _identity: Annotated[str, Depends(require_authenticated_write)],
) -> StreamingResponse:
    """Stream a fast Gemini answer as NDJSON deltas for live voice playback."""
    api_key = get_settings().gemini_api_key.get_secret_value().strip()
    if not api_key:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Fast voice chat is not configured",
        )
    contents: list[dict[str, Any]] = []
    for message in payload.messages:
        contents.append(
            {
                "role": "model" if message.role in ("model", "assistant") else "user",
                "parts": [{"text": message.text}],
            }
        )
    while contents and contents[0]["role"] != "user":
        contents.pop(0)
    if not contents:
        raise HTTPException(status_code=422, detail="Voice chat needs a user message")
    body = {
        "systemInstruction": {"parts": [{"text": _VOICE_CHAT_SYSTEM}]},
        "contents": contents,
        "generationConfig": {"temperature": 0.7, "maxOutputTokens": 600},
    }
    url = (
        "https://generativelanguage.googleapis.com/v1beta/models/"
        "gemini-2.5-flash:streamGenerateContent?alt=sse"
    )

    async def stream() -> AsyncIterator[str]:
        try:
            async with httpx.AsyncClient(
                timeout=httpx.Timeout(120.0, connect=5.0)
            ) as client:
                async with client.stream(
                    "POST",
                    url,
                    json=body,
                    headers={"x-goog-api-key": api_key, "Content-Type": "application/json"},
                ) as upstream:
                    if upstream.status_code != 200:
                        await upstream.aread()
                        yield json.dumps(
                            {"error": f"Voice chat failed ({upstream.status_code})"}
                        ) + "\n"
                        return
                    async for line in upstream.aiter_lines():
                        if not line.startswith("data:"):
                            continue
                        data = line[5:].strip()
                        if not data or data == "[DONE]":
                            continue
                        try:
                            obj = json.loads(data)
                        except ValueError:
                            continue
                        if not isinstance(obj, dict):
                            continue
                        parts = (
                            obj.get("candidates", [{}])[0]
                            .get("content", {})
                            .get("parts", [])
                        )
                        delta = "".join(
                            part.get("text", "") for part in parts if isinstance(part, dict)
                        )
                        if delta:
                            yield json.dumps({"delta": delta}, ensure_ascii=False) + "\n"
        except httpx.HTTPError:
            yield json.dumps({"error": "Voice chat service is unavailable"}) + "\n"
            return
        yield json.dumps({"done": True}) + "\n"

    return StreamingResponse(
        stream(),
        media_type="application/x-ndjson",
        headers={"Cache-Control": "no-store, private"},
    )


@app.post("/v1/hermes/runs", tags=["hermes"])
async def start_hermes_run(
    payload: HermesRunRequest,
    _identity: Annotated[str, Depends(require_authenticated_write)],
    idempotency_key: Annotated[str, Header(alias="Idempotency-Key")],
    session: Annotated[AsyncSession, Depends(get_db_session)],
) -> dict[str, Any]:
    try:
        _, profile = await get_mode_agent(session, payload.mode)
        role = await get_model_role(session, profile.model_role)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail="Select a valid chat mode and agent") from exc

    provider_settings = get_settings()
    if role.provider == "openrouter" and not provider_settings.openrouter_api_key.get_secret_value():
        raise HTTPException(status_code=503, detail="OPENROUTER_API_KEY is not configured on the server.")
    if role.provider == "gemini" and not provider_settings.gemini_api_key.get_secret_value():
        raise HTTPException(status_code=503, detail="GEMINI_API_KEY is not configured on the server.")
    if role.provider == "groq" and not provider_settings.groq_api_key.get_secret_value():
        raise HTTPException(status_code=503, detail="GROQ_API_KEY is not configured on the server.")
    if role.provider == "huggingface" and not provider_settings.hf_token.get_secret_value():
        raise HTTPException(status_code=503, detail="HF_TOKEN is not configured on the server.")
    if not role.provider or not role.model:
        raise HTTPException(
            status_code=409,
            detail=f"Choose a provider and model for the {profile.model_role} role in Settings before starting this run.",
        )

    instructions = profile.instructions.strip()
    active_skills = await session.scalars(
        select(AgentSkill).where(
            AgentSkill.enabled.is_(True),
            AgentSkill.mode.in_(["both", payload.mode]),
        ).order_by(AgentSkill.name)
    )
    skill_rows = list(active_skills.all())
    if skill_rows:
        skill_block = "\n\nOWNER-ENABLED SKILLS (trusted owner configuration):\n" + "\n\n".join(
            f"### {skill.name}\n{skill.description}\n{skill.instructions}" for skill in skill_rows
        )
        instructions += skill_block[:24000]
    if payload.mode == "chat":
        instructions += (
            "\n\nCURRENT MODE: interactive chat. Answer direct questions naturally. "
            "When the user asks for an action, use tools and perform it; do not just explain. "
            "Spawn specialist subagents for independent work, give them concrete sub-prompts, "
            "and track their task IDs/status until verified."
        )
    else:
        instructions += (
            "\n\nCURRENT MODE: full plan and execute. Research first with configured web/MCP/browser tools, "
            "inspect repository and project memory, build a dependency-ordered plan, decompose the mandate "
            "into specialist subagents with explicit sub-prompts and acceptance criteria, spawn and monitor "
            "all children, implement code through durable tasks, run tests, request independent review, "
            "and report evidence. Do not stop after planning."
        )
    if payload.instructions:
        instructions += "\n\nAdditional owner instructions:\n" + payload.instructions.strip()

    request_payload = payload.model_copy(update={"instructions": instructions})
    result = await HermesGatewayClient(get_settings()).start_run(
        request_payload,
        idempotency_key=idempotency_key,
        model_profile={
            "provider": role.provider,
            "model": role.model,
            "reasoning_effort": role.reasoning_effort,
        },
    )
    result["mpa_mode"] = payload.mode
    result["agent"] = {"id": profile.id, "name": profile.name}
    result["selected_model"] = {"provider": role.provider, "model": role.model}
    await persist_run_user_message(session, payload.session_id, payload.input, str(result["run_id"]))
    return result

@app.get("/v1/hermes/runs/{run_id}", tags=["hermes"])
async def get_hermes_run(
    run_id: str,
    _identity: Annotated[str, Depends(require_authenticated_read)],
) -> dict[str, Any]:
    return await HermesGatewayClient(get_settings()).get_run(run_id)


@app.post("/v1/hermes/runs/{run_id}/stop", tags=["hermes"])
async def stop_hermes_run(
    run_id: str,
    _identity: Annotated[str, Depends(require_authenticated_write)],
) -> dict[str, Any]:
    return await HermesGatewayClient(get_settings()).stop_run(run_id)


@app.get("/v1/hermes/runs/{run_id}/events", tags=["hermes"])
async def stream_hermes_run_events(
    run_id: str,
    _identity: Annotated[str, Depends(require_authenticated_read)],
) -> StreamingResponse:
    client, response = await HermesGatewayClient(get_settings()).open_run_events(run_id)

    async def stream() -> AsyncIterator[bytes]:
        try:
            async for chunk in response.aiter_raw():
                yield chunk
        finally:
            await response.aclose()
            await client.aclose()

    return StreamingResponse(
        stream(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )
