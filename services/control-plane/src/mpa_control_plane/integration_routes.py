from __future__ import annotations

from typing import Annotated, Any

import httpx
from fastapi import APIRouter, Depends, HTTPException, Query

from .auth import require_authenticated_read, require_authenticated_write
from .config import get_settings

router = APIRouter()


async def _worker_request(path: str, payload: dict[str, Any] | None = None, *, timeout: float = 180.0) -> Any:
    settings = get_settings()
    token = settings.api_token.get_secret_value()
    if not token:
        raise HTTPException(status_code=503, detail="Internal task-worker authentication is not configured")
    try:
        async with httpx.AsyncClient(timeout=httpx.Timeout(timeout, connect=5.0)) as client:
            response = await client.request(
                "POST" if payload is not None else "GET",
                settings.task_dispatcher_url.rstrip("/") + path,
                headers={"Authorization": "Bearer " + token},
                json=payload,
            )
            response.raise_for_status()
            return response.json() if response.content else {"status": "ok"}
    except httpx.HTTPStatusError as exc:
        code = exc.response.status_code if 400 <= exc.response.status_code < 500 else 502
        detail = "Integration request failed"
        try:
            data = exc.response.json()
            if isinstance(data, dict) and isinstance(data.get("detail"), str):
                detail = data["detail"][:700]
        except ValueError:
            pass
        raise HTTPException(status_code=code, detail=detail) from exc
    except httpx.TimeoutException as exc:
        raise HTTPException(status_code=504, detail="Integration operation timed out") from exc
    except httpx.HTTPError as exc:
        raise HTTPException(status_code=502, detail="Task worker is unavailable") from exc


@router.get("/v1/integrations/status", tags=["integrations"])
async def integrations_status(
    _identity: Annotated[str, Depends(require_authenticated_read)],
) -> dict[str, Any]:
    result = await _worker_request("/internal/integrations/status")
    settings = get_settings()
    result["n8n_configured"] = bool(
        settings.n8n_mcp_server_url.strip() and settings.n8n_mcp_api_key.get_secret_value()
    )
    result["providers"] = {
        "openrouter": bool(settings.openrouter_api_key.get_secret_value()),
        "gemini": bool(settings.gemini_api_key.get_secret_value()),
        "huggingface": bool(settings.hf_token.get_secret_value()),
    }
    return result


@router.post("/v1/integrations/kaggle/kernels/list", tags=["integrations"])
async def kaggle_list(
    _identity: Annotated[str, Depends(require_authenticated_read)],
    limit: Annotated[int, Query(ge=1, le=100)] = 20,
) -> Any:
    return await _worker_request("/internal/integrations/kaggle/kernels/list?limit=" + str(limit), {})


@router.post("/v1/integrations/kaggle/kernels/push", tags=["integrations"])
async def kaggle_push(
    payload: dict[str, Any],
    _identity: Annotated[str, Depends(require_authenticated_write)],
) -> Any:
    return await _worker_request("/internal/integrations/kaggle/kernels/push", payload, timeout=21600.0)


@router.post("/v1/integrations/kaggle/kernels/status", tags=["integrations"])
async def kaggle_status(payload: dict[str, Any], _identity: Annotated[str, Depends(require_authenticated_read)]) -> Any:
    return await _worker_request("/internal/integrations/kaggle/kernels/status", payload)


@router.post("/v1/integrations/kaggle/kernels/logs", tags=["integrations"])
async def kaggle_logs(payload: dict[str, Any], _identity: Annotated[str, Depends(require_authenticated_read)]) -> Any:
    return await _worker_request("/internal/integrations/kaggle/kernels/logs", payload, timeout=240.0)


@router.post("/v1/integrations/kaggle/kernels/output", tags=["integrations"])
async def kaggle_output(payload: dict[str, Any], _identity: Annotated[str, Depends(require_authenticated_write)]) -> Any:
    return await _worker_request("/internal/integrations/kaggle/kernels/output", payload, timeout=1900.0)


@router.post("/v1/integrations/kaggle/kernels/pull", tags=["integrations"])
async def kaggle_pull(payload: dict[str, Any], _identity: Annotated[str, Depends(require_authenticated_write)]) -> Any:
    return await _worker_request("/internal/integrations/kaggle/kernels/pull", payload, timeout=360.0)


@router.post("/v1/integrations/huggingface/buckets/create", tags=["integrations"])
async def hf_bucket_create(payload: dict[str, Any], _identity: Annotated[str, Depends(require_authenticated_write)]) -> Any:
    return await _worker_request("/internal/integrations/huggingface/buckets/create", payload, timeout=240.0)


@router.post("/v1/integrations/huggingface/buckets/list", tags=["integrations"])
async def hf_bucket_list(payload: dict[str, Any], _identity: Annotated[str, Depends(require_authenticated_read)]) -> Any:
    return await _worker_request("/internal/integrations/huggingface/buckets/list", payload, timeout=240.0)


@router.post("/v1/integrations/huggingface/buckets/sync", tags=["integrations"])
async def hf_bucket_sync(payload: dict[str, Any], _identity: Annotated[str, Depends(require_authenticated_write)]) -> Any:
    return await _worker_request("/internal/integrations/huggingface/buckets/sync", payload, timeout=1900.0)
