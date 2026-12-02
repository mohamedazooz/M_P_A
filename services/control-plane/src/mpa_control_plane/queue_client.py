from typing import Any

import httpx
from opentelemetry.propagate import inject

from .config import get_settings


async def _post(path: str, payload: dict[str, Any]) -> dict[str, Any]:
    settings = get_settings()
    token = settings.api_token.get_secret_value()
    if not token:
        raise RuntimeError("MPA service token is not configured")

    try:
        async with httpx.AsyncClient(timeout=15.0) as client:
            headers = {"Authorization": f"Bearer {token}"}
            inject(headers)
            response = await client.post(
                settings.task_dispatcher_url.rstrip("/") + path,
                headers=headers,
                json=payload,
            )
            response.raise_for_status()
            data = response.json()
    except httpx.HTTPStatusError as exc:
        raise RuntimeError("Task queue rejected the job request") from exc
    except httpx.HTTPError as exc:
        raise RuntimeError("Task queue is unavailable") from exc

    if not isinstance(data, dict):
        raise RuntimeError("Task queue returned an invalid response")
    return data


async def start_task_job(payload: dict[str, Any], job_id: str) -> None:
    await _post("/internal/jobs/start", {"workflow_id": job_id, "payload": payload})


async def cancel_task_job(job_id: str) -> None:
    await _post("/internal/jobs/cancel", {"workflow_id": job_id})
