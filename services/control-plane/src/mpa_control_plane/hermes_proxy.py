import re
from typing import Any, Literal

import httpx
from fastapi import HTTPException, status
from pydantic import BaseModel, Field

from .config import Settings


_RUN_ID = re.compile(r"^[A-Za-z0-9_-]{1,128}$")


class HermesRunRequest(BaseModel):
    input: str = Field(min_length=1, max_length=20_000)
    mode: Literal["chat", "plan_execute"] = "chat"
    project_slug: str | None = Field(default=None, pattern=r"^[a-z0-9][a-z0-9_-]{0,79}$")
    session_id: str | None = Field(default=None, min_length=1, max_length=128)
    instructions: str | None = Field(default=None, max_length=8_000)
    conversation_history: list[dict[str, Any]] | None = None
    previous_response_id: str | None = Field(default=None, max_length=128)


class HermesGatewayClient:
    def __init__(self, settings: Settings):
        self.base_url = settings.hermes_api_server_url.rstrip("/")
        self.api_key = settings.hermes_api_server_key.get_secret_value()

    def _headers(self, idempotency_key: str | None = None) -> dict[str, str]:
        if not self.api_key:
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail="Hermes API server is not configured",
            )
        headers = {"Authorization": f"Bearer {self.api_key}"}
        if idempotency_key:
            headers["Idempotency-Key"] = idempotency_key
        return headers

    async def start_run(
        self,
        payload: HermesRunRequest,
        *,
        idempotency_key: str,
        model_profile: dict[str, str] | None = None,
    ) -> dict[str, Any]:
        if (
            not idempotency_key
            or not 1 <= len(idempotency_key) <= 255
            or any(ord(char) < 0x21 or ord(char) > 0x7E for char in idempotency_key)
        ):
            raise HTTPException(status_code=400, detail="Invalid Idempotency-Key")

        body = payload.model_dump(exclude_none=True, exclude={"project_slug", "mode"})
        if model_profile:
            body["provider"] = model_profile["provider"]
            body["model"] = model_profile["model"]
            body["model_options"] = {"reasoning_effort": model_profile["reasoning_effort"]}
        headers = self._headers(idempotency_key)
        scope = f"project:{payload.project_slug}" if payload.project_slug else "global"
        session_suffix = f":session:{payload.session_id}" if payload.session_id else ""
        headers["X-Hermes-Session-Key"] = f"mpa:owner:web:{scope}{session_suffix}"

        try:
            async with httpx.AsyncClient(timeout=30.0) as client:
                response = await client.post(
                    f"{self.base_url}/v1/runs",
                    headers=headers,
                    json=body,
                )
                response.raise_for_status()
                result = response.json()
        except httpx.TimeoutException as exc:
            raise HTTPException(status_code=504, detail="Hermes run admission timed out") from exc
        except httpx.HTTPStatusError as exc:
            raise HTTPException(
                status_code=502,
                detail="Hermes API server rejected the run request",
            ) from exc
        except httpx.RequestError as exc:
            raise HTTPException(
                status_code=502,
                detail="Hermes API server is unavailable",
            ) from exc

        if not isinstance(result, dict) or not isinstance(result.get("run_id"), str):
            raise HTTPException(
                status_code=502,
                detail="Hermes API server returned an invalid run response",
            )
        return result

    async def get_run(self, run_id: str) -> dict[str, Any]:
        self._validate_run_id(run_id)
        try:
            async with httpx.AsyncClient(timeout=15.0) as client:
                response = await client.get(
                    f"{self.base_url}/v1/runs/{run_id}",
                    headers=self._headers(),
                )
                response.raise_for_status()
                return response.json()
        except httpx.HTTPStatusError as exc:
            code = exc.response.status_code if exc.response.status_code in (404, 409) else 502
            raise HTTPException(status_code=code, detail="Unable to retrieve Hermes run") from exc
        except httpx.RequestError as exc:
            raise HTTPException(status_code=502, detail="Hermes API server is unavailable") from exc

    async def stop_run(self, run_id: str) -> dict[str, Any]:
        self._validate_run_id(run_id)
        try:
            async with httpx.AsyncClient(timeout=15.0) as client:
                response = await client.post(
                    f"{self.base_url}/v1/runs/{run_id}/stop",
                    headers=self._headers(),
                )
                response.raise_for_status()
                return response.json() if response.content else {"status": "stop_requested"}
        except httpx.HTTPStatusError as exc:
            code = exc.response.status_code if exc.response.status_code in (404, 409) else 502
            raise HTTPException(status_code=code, detail="Unable to stop Hermes run") from exc
        except httpx.RequestError as exc:
            raise HTTPException(status_code=502, detail="Hermes API server is unavailable") from exc

    async def open_run_events(self, run_id: str) -> tuple[httpx.AsyncClient, httpx.Response]:
        self._validate_run_id(run_id)
        client = httpx.AsyncClient(timeout=None)
        request = client.build_request(
            "GET",
            f"{self.base_url}/v1/runs/{run_id}/events",
            headers=self._headers(),
        )
        try:
            response = await client.send(request, stream=True)
        except httpx.RequestError as exc:
            await client.aclose()
            raise HTTPException(status_code=502, detail="Hermes event stream is unavailable") from exc

        if response.status_code >= 400:
            await response.aread()
            code = response.status_code if response.status_code in (404, 409) else 502
            await response.aclose()
            await client.aclose()
            raise HTTPException(status_code=code, detail="Unable to open Hermes event stream")
        return client, response

    @staticmethod
    def _validate_run_id(run_id: str) -> None:
        if not _RUN_ID.fullmatch(run_id):
            raise HTTPException(status_code=400, detail="Invalid Hermes run ID")
