import asyncio
import re
import secrets
from datetime import datetime, timezone
from collections.abc import AsyncIterator
from typing import Annotated, Any

import httpx
from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError, VerifyMismatchError
from fastapi import Depends, FastAPI, Header, HTTPException, Request, status
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field
from sqlalchemy import text
from starlette.middleware.sessions import SessionMiddleware

from .auth import require_authenticated_read, require_authenticated_write
from .config import get_settings
from .database import engine
from .hermes_proxy import HermesGatewayClient, HermesRunRequest
from .sessions import router as sessions_router
from .tasks import router as tasks_router
from .plans import router as plans_router

settings_at_start = get_settings()
app = FastAPI(
    title="M_P_A Control Plane",
    version="0.1.0",
    description="Policy-enforcing API for Hermes, durable tasks, and live sessions.",
)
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


class LoginRequest(BaseModel):
    password: str = Field(min_length=1, max_length=1024)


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
        worker_result, hermes_result, openhands_result, bridge_result = await asyncio.gather(
            probe(client, settings.task_dispatcher_url.rstrip("/") + "/healthz"),
            probe(client, settings.hermes_api_server_url.rstrip("/") + "/health"),
            probe(client, settings.openhands_agent_server_url.rstrip("/") + "/ready"),
            probe(client, settings.mcp_bridge_url.rstrip("/") + "/healthz"),
        )

    worker_status, worker_data = worker_result
    hermes_status, _ = hermes_result
    openhands_status, _ = openhands_result
    bridge_status, _ = bridge_result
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
        "realtime": {
            "ready": bool(settings.openai_api_key.get_secret_value()),
            "model": settings.realtime_model,
        },
        "worker": {"concurrency": worker_data.get("worker_concurrency", 1)},
    }


@app.post("/v1/auth/login", tags=["auth"])
async def login(payload: LoginRequest, request: Request) -> dict[str, str]:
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


@app.post("/v1/hermes/runs", tags=["hermes"])
async def start_hermes_run(
    payload: HermesRunRequest,
    _identity: Annotated[str, Depends(require_authenticated_write)],
    idempotency_key: Annotated[str, Header(alias="Idempotency-Key")],
) -> dict[str, Any]:
    return await HermesGatewayClient(get_settings()).start_run(
        payload,
        idempotency_key=idempotency_key,
    )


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
