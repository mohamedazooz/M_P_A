import httpx
from .config import get_settings


async def _post_dispatcher(path: str, payload: dict) -> dict:
    settings = get_settings()
    token = settings.api_token.get_secret_value()
    if not token:
        raise RuntimeError("MPA service token is not configured")
    url = settings.task_dispatcher_url.rstrip("/") + path
    try:
        async with httpx.AsyncClient(timeout=15.0) as client:
            response = await client.post(
                url,
                headers={"Authorization": "Bearer " + token},
                json=payload,
            )
            response.raise_for_status()
            result = response.json()
    except httpx.HTTPStatusError as exc:
        raise RuntimeError("Task dispatcher rejected the workflow request") from exc
    except httpx.HTTPError as exc:
        raise RuntimeError("Task dispatcher is unavailable") from exc
    if not isinstance(result, dict):
        raise RuntimeError("Task dispatcher returned an invalid response")
    return result


async def start_task_workflow(payload: dict, workflow_id: str) -> None:
    await _post_dispatcher(
        "/internal/workflows/start",
        {"workflow_id": workflow_id, "payload": payload},
    )


async def cancel_task_workflow(workflow_id: str) -> None:
    await _post_dispatcher(
        "/internal/workflows/cancel",
        {"workflow_id": workflow_id},
    )
