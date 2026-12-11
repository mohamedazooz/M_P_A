from __future__ import annotations

import time
from typing import Annotated, Any, Literal
from urllib.parse import quote

import httpx
from fastapi import APIRouter, Depends, HTTPException, Query, status
from pydantic import BaseModel, Field
from sqlalchemy.ext.asyncio import AsyncSession

from .auth import require_authenticated_read, require_authenticated_write
from .config import get_settings
from .database import get_db_session
from .model_roles import ROLE_LABELS, get_model_role, list_model_roles, model_role_view

router = APIRouter()
ProviderName = Literal["openrouter", "gemini", "groq", "huggingface"]


class ModelRoleUpdate(BaseModel):
    provider: ProviderName
    model: str = Field(
        min_length=2,
        max_length=180,
        pattern=r"^[A-Za-z0-9][A-Za-z0-9._:/+\-]{0,179}$",
    )
    reasoning_effort: Literal["none", "minimal", "low", "medium", "high", "xhigh"] = "medium"


@router.get("/v1/models/roles", tags=["models"])
async def read_model_roles(
    _identity: Annotated[str, Depends(require_authenticated_read)],
    session: Annotated[AsyncSession, Depends(get_db_session)],
) -> dict[str, Any]:
    rows = await list_model_roles(session)
    return {"roles": [model_role_view(row) for row in rows]}


@router.put("/v1/models/roles/{role}", tags=["models"])
async def update_model_role(
    role: str,
    payload: ModelRoleUpdate,
    _identity: Annotated[str, Depends(require_authenticated_write)],
    session: Annotated[AsyncSession, Depends(get_db_session)],
) -> dict[str, Any]:
    if role not in ROLE_LABELS:
        raise HTTPException(status_code=404, detail="Unknown model role")
    row = await get_model_role(session, role)
    row.provider = payload.provider
    row.model = payload.model.strip()
    row.reasoning_effort = payload.reasoning_effort
    row.configured = True
    await session.commit()
    await session.refresh(row)
    return model_role_view(row)


@router.get("/v1/models/providers", tags=["models"])
async def provider_readiness(
    _identity: Annotated[str, Depends(require_authenticated_read)],
) -> dict[str, Any]:
    settings = get_settings()
    return {
        "providers": {
            "openrouter": {"configured": bool(settings.openrouter_api_key.get_secret_value())},
            "gemini": {"configured": bool(settings.gemini_api_key.get_secret_value())},
            "groq": {"configured": bool(settings.groq_api_key.get_secret_value())},
            "huggingface": {"configured": bool(settings.hf_token.get_secret_value())},
        },
    }

@router.get("/v1/models/catalog", tags=["models"])
async def model_catalog(
    _identity: Annotated[str, Depends(require_authenticated_read)],
    provider: ProviderName,
    query: Annotated[str | None, Query(max_length=120)] = None,
    limit: Annotated[int, Query(ge=1, le=100)] = 40,
) -> dict[str, Any]:
    """Return a provider-specific live catalog; API keys never reach the browser."""
    settings = get_settings()
    needle = (query or "").strip().lower()

    if provider == "openrouter":
        url = "https://openrouter.ai/api/v1/models"
        headers: dict[str, str] = {}
    elif provider == "gemini":
        api_key = settings.gemini_api_key.get_secret_value()
        if not api_key:
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail="GEMINI_API_KEY is not configured on the server",
            )
        url = "https://generativelanguage.googleapis.com/v1beta/models"
        headers = {"x-goog-api-key": api_key}
    elif provider == "groq":
        api_key = settings.groq_api_key.get_secret_value()
        if not api_key:
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail="GROQ_API_KEY is not configured on the server",
            )
        url = "https://api.groq.com/openai/v1/models"
        headers = {"Authorization": "Bearer " + api_key}
    else:
        api_key = settings.hf_token.get_secret_value()
        if not api_key:
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail="HF_TOKEN is not configured on the server",
            )
        url = "https://router.huggingface.co/v1/models"
        headers = {"Authorization": "Bearer " + api_key}

    try:
        async with httpx.AsyncClient(timeout=httpx.Timeout(15.0, connect=5.0)) as client:
            response = await client.get(url, headers=headers)
            response.raise_for_status()
            payload = response.json()
    except httpx.HTTPStatusError as exc:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail=f"{provider} model catalog request failed",
        ) from exc
    except (httpx.HTTPError, ValueError) as exc:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail=f"{provider} model catalog is temporarily unavailable",
        ) from exc

    entries = payload.get("data", []) if provider in {"openrouter", "groq", "huggingface"} else payload.get("models", [])
    models: list[dict[str, Any]] = []
    for item in entries:
        if not isinstance(item, dict):
            continue
        if provider == "openrouter":
            model_id = item.get("id")
            if not isinstance(model_id, str):
                continue
            name = str(item.get("name") or model_id)
            pricing = item.get("pricing") or {}
            context_length = item.get("context_length")
            supported = item.get("supported_parameters") or []
            prompt_price = pricing.get("prompt")
            completion_price = pricing.get("completion")
        elif provider == "gemini":
            raw_name = item.get("name")
            if not isinstance(raw_name, str):
                continue
            supported_methods = item.get("supportedGenerationMethods") or []
            if "generateContent" not in supported_methods:
                continue
            model_id = raw_name.removeprefix("models/")
            name = str(item.get("displayName") or model_id)
            context_length = item.get("inputTokenLimit")
            supported = ["tools", "tool_choice"]
            prompt_price = None
            completion_price = None
        elif provider == "groq":
            if item.get("active") is False:
                continue
            model_id = item.get("id")
            if not isinstance(model_id, str) or not model_id.strip():
                continue
            name = str(item.get("owned_by") or model_id)
            context_length = item.get("context_window") or item.get("max_context_tokens")
            supported = ["tools", "tool_choice"]
            prompt_price = None
            completion_price = None
        else:
            model_id = item.get("id")
            if not isinstance(model_id, str) or not model_id.strip():
                continue
            name = str(item.get("name") or model_id)
            provider_rows = item.get("providers") or []
            provider_rows = [row for row in provider_rows if isinstance(row, dict)]
            context_values = [
                row.get("context_length") for row in provider_rows
                if isinstance(row.get("context_length"), int)
            ]
            context_length = max(context_values) if context_values else item.get("context_length")
            supports_tools = any(
                row.get("supports_tools") is True
                or "tools" in (row.get("supported_parameters") or [])
                for row in provider_rows
            )
            supported = ["tools", "tool_choice"] if supports_tools else []
            pricing_rows = [row.get("pricing") for row in provider_rows if isinstance(row.get("pricing"), dict)]
            pricing = pricing_rows[0] if pricing_rows else {}
            prompt_price = pricing.get("input") or pricing.get("prompt")
            completion_price = pricing.get("output") or pricing.get("completion")

        if needle and needle not in model_id.lower() and needle not in name.lower():
            continue
        models.append({
            "id": model_id,
            "name": name,
            "context_length": context_length,
            "prompt_price_per_token": prompt_price,
            "completion_price_per_token": completion_price,
            "supported_parameters": supported,
        })
        if len(models) >= limit:
            break

    return {"provider": provider, "count": len(models), "models": models}


@router.post("/v1/models/roles/{role}/test", tags=["models"])
async def test_model_role(
    role: str,
    _identity: Annotated[str, Depends(require_authenticated_write)],
    session: Annotated[AsyncSession, Depends(get_db_session)],
) -> dict[str, Any]:
    if role not in ROLE_LABELS:
        raise HTTPException(status_code=404, detail="Unknown model role")
    model = await get_model_role(session, role)
    if not model.provider or not model.model:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Choose a provider and model for this role before testing it",
        )

    settings = get_settings()
    started = time.perf_counter()
    tool_calling = False
    provider_used: str | None = None
    usage: dict[str, Any] = {}

    if model.provider == "openrouter":
        api_key = settings.openrouter_api_key.get_secret_value()
        if not api_key:
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail="OPENROUTER_API_KEY is not configured on the server",
            )
        body: dict[str, Any] = {
            "model": model.model,
            "messages": [{"role": "user", "content": "Call mpa_model_probe with ok=true."}],
            "tools": [{
                "type": "function",
                "function": {
                    "name": "mpa_model_probe",
                    "description": "Connectivity test function.",
                    "parameters": {
                        "type": "object",
                        "properties": {"ok": {"type": "boolean"}},
                        "required": ["ok"],
                        "additionalProperties": False,
                    },
                },
            }],
            "tool_choice": {"type": "function", "function": {"name": "mpa_model_probe"}},
            "max_tokens": 64,
            "temperature": 0,
        }
        if model.reasoning_effort != "none":
            body["reasoning_effort"] = model.reasoning_effort
        try:
            async with httpx.AsyncClient(timeout=httpx.Timeout(35.0, connect=6.0)) as client:
                response = await client.post(
                    "https://openrouter.ai/api/v1/chat/completions",
                    headers={"Authorization": "Bearer " + api_key, "Content-Type": "application/json"},
                    json=body,
                )
                response.raise_for_status()
                result = response.json()
        except httpx.HTTPStatusError as exc:
            raise HTTPException(
                status_code=status.HTTP_502_BAD_GATEWAY,
                detail="OpenRouter rejected this model's tool-calling test",
            ) from exc
        except (httpx.HTTPError, ValueError) as exc:
            raise HTTPException(
                status_code=status.HTTP_502_BAD_GATEWAY,
                detail="OpenRouter model test failed or timed out",
            ) from exc
        choices = result.get("choices") or []
        message = choices[0].get("message", {}) if choices else {}
        tool_calling = bool(message.get("tool_calls"))
        provider_used = result.get("provider")
        usage = result.get("usage") or {}

    elif model.provider == "gemini":
        api_key = settings.gemini_api_key.get_secret_value()
        if not api_key:
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail="GEMINI_API_KEY is not configured on the server",
            )
        body = {
            "contents": [{
                "role": "user",
                "parts": [{"text": "Call mpa_model_probe with ok=true."}],
            }],
            "tools": [{
                "functionDeclarations": [{
                    "name": "mpa_model_probe",
                    "description": "Connectivity test function.",
                    "parameters": {
                        "type": "OBJECT",
                        "properties": {"ok": {"type": "BOOLEAN"}},
                        "required": ["ok"],
                    },
                }],
            }],
            "toolConfig": {
                "functionCallingConfig": {
                    "mode": "ANY",
                    "allowedFunctionNames": ["mpa_model_probe"],
                },
            },
            "generationConfig": {"temperature": 0, "maxOutputTokens": 64},
        }
        endpoint = (
            "https://generativelanguage.googleapis.com/v1beta/models/"
            + quote(model.model, safe="-_.")
            + ":generateContent"
        )
        try:
            async with httpx.AsyncClient(timeout=httpx.Timeout(35.0, connect=6.0)) as client:
                response = await client.post(
                    endpoint,
                    headers={"x-goog-api-key": api_key, "Content-Type": "application/json"},
                    json=body,
                )
                response.raise_for_status()
                result = response.json()
        except httpx.HTTPStatusError as exc:
            raise HTTPException(
                status_code=status.HTTP_502_BAD_GATEWAY,
                detail="Google Gemini rejected this model's tool-calling test",
            ) from exc
        except (httpx.HTTPError, ValueError) as exc:
            raise HTTPException(
                status_code=status.HTTP_502_BAD_GATEWAY,
                detail="Google Gemini model test failed or timed out",
            ) from exc
        candidates = result.get("candidates") or []
        parts = ((candidates[0].get("content") or {}).get("parts") or []) if candidates else []
        tool_calling = any(isinstance(part, dict) and part.get("functionCall") for part in parts)
        usage = result.get("usageMetadata") or {}
        usage = {
            "prompt_tokens": usage.get("promptTokenCount"),
            "completion_tokens": usage.get("candidatesTokenCount"),
            "total_tokens": usage.get("totalTokenCount"),
        }
        provider_used = "google"

    elif model.provider == "groq":
        api_key = settings.groq_api_key.get_secret_value()
        if not api_key:
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail="GROQ_API_KEY is not configured on the server",
            )
        body = {
            "model": model.model,
            "messages": [{"role": "user", "content": "Call mpa_model_probe with ok=true."}],
            "tools": [{
                "type": "function",
                "function": {
                    "name": "mpa_model_probe",
                    "description": "Connectivity test function.",
                    "parameters": {
                        "type": "object",
                        "properties": {"ok": {"type": "boolean"}},
                        "required": ["ok"],
                        "additionalProperties": False,
                    },
                },
            }],
            "tool_choice": {"type": "function", "function": {"name": "mpa_model_probe"}},
            "max_tokens": 64,
            "temperature": 0,
        }
        try:
            async with httpx.AsyncClient(timeout=httpx.Timeout(35.0, connect=6.0)) as client:
                response = await client.post(
                    "https://api.groq.com/openai/v1/chat/completions",
                    headers={
                        "Authorization": "Bearer " + api_key,
                        "Content-Type": "application/json",
                    },
                    json=body,
                )
                response.raise_for_status()
                result = response.json()
        except httpx.HTTPStatusError as exc:
            raise HTTPException(
                status_code=status.HTTP_502_BAD_GATEWAY,
                detail="Groq rejected this model's tool-calling test",
            ) from exc
        except (httpx.HTTPError, ValueError) as exc:
            raise HTTPException(
                status_code=status.HTTP_502_BAD_GATEWAY,
                detail="Groq model test failed or timed out",
            ) from exc
        choices = result.get("choices") or []
        message = choices[0].get("message", {}) if choices else {}
        tool_calling = bool(message.get("tool_calls"))
        provider_used = "groq"
        usage = result.get("usage") or {}

    elif model.provider == "huggingface":
        api_key = settings.hf_token.get_secret_value()
        if not api_key:
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail="HF_TOKEN is not configured on the server",
            )
        body = {
            "model": model.model,
            "messages": [{"role": "user", "content": "Call mpa_model_probe with ok=true."}],
            "tools": [{
                "type": "function",
                "function": {
                    "name": "mpa_model_probe",
                    "description": "Connectivity test function.",
                    "parameters": {
                        "type": "object",
                        "properties": {"ok": {"type": "boolean"}},
                        "required": ["ok"],
                        "additionalProperties": False,
                    },
                },
            }],
            "tool_choice": {"type": "function", "function": {"name": "mpa_model_probe"}},
            "max_tokens": 64,
            "temperature": 0,
        }
        if model.reasoning_effort != "none":
            body["reasoning_effort"] = model.reasoning_effort
        try:
            async with httpx.AsyncClient(timeout=httpx.Timeout(45.0, connect=8.0)) as client:
                response = await client.post(
                    "https://router.huggingface.co/v1/chat/completions",
                    headers={
                        "Authorization": "Bearer " + api_key,
                        "Content-Type": "application/json",
                    },
                    json=body,
                )
                response.raise_for_status()
                result = response.json()
        except httpx.HTTPStatusError as exc:
            raise HTTPException(
                status_code=status.HTTP_502_BAD_GATEWAY,
                detail="Hugging Face Inference Providers rejected this model's tool-calling test",
            ) from exc
        except (httpx.HTTPError, ValueError) as exc:
            raise HTTPException(
                status_code=status.HTTP_502_BAD_GATEWAY,
                detail="Hugging Face model test failed or timed out",
            ) from exc
        choices = result.get("choices") or []
        message = choices[0].get("message", {}) if choices else {}
        tool_calling = bool(message.get("tool_calls"))
        provider_used = (
            response.headers.get("x-inference-provider")
            or result.get("provider")
            or "huggingface-router"
        )
        usage = result.get("usage") or {}

    elapsed_ms = round((time.perf_counter() - started) * 1000)
    total_tokens = usage.get("total_tokens") or usage.get("totalTokenCount")
    return {
        "role": role,
        "provider": model.provider,
        "provider_used": provider_used,
        "model": model.model,
        "status": "passed" if tool_calling else "connected_tool_call_not_confirmed",
        "tool_calling": tool_calling,
        "latency_ms": elapsed_ms,
        "usage": {
            "prompt_tokens": usage.get("prompt_tokens"),
            "completion_tokens": usage.get("completion_tokens"),
            "total_tokens": total_tokens,
        },
        "message": "Provider connectivity and forced tool-call test completed."
        if tool_calling
        else "The model responded, but the forced tool call was not returned.",
    }
