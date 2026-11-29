import asyncio

import pytest
from fastapi import HTTPException
from pydantic import SecretStr, ValidationError

from mpa_task_worker.config import get_settings
from mpa_task_worker.service import (
    CancelJobRequest,
    StartJobRequest,
    app,
    require_service_token,
)


def test_fastapi_application_registers_durable_job_routes() -> None:
    paths = {route.path for route in app.routes}
    assert app.title == "M_P_A Durable Task Dispatcher"
    assert "/healthz" in paths
    assert "/internal/jobs/start" in paths
    assert "/internal/jobs/cancel" in paths


def test_job_requests_validate_stable_workflow_ids() -> None:
    valid = StartJobRequest.model_validate(
        {"workflow_id": "task_123", "payload": {"task_id": "task_123"}}
    )
    assert valid.workflow_id == "task_123"
    assert CancelJobRequest.model_validate({"workflow_id": "task_123"})

    with pytest.raises(ValidationError):
        StartJobRequest.model_validate({"workflow_id": "bad/id", "payload": {}})


def test_internal_service_token_is_required(monkeypatch: pytest.MonkeyPatch) -> None:
    settings = get_settings()
    monkeypatch.setattr(settings, "api_token", SecretStr("test-service-token"))

    assert asyncio.run(require_service_token("Bearer test-service-token")) == "service"
    with pytest.raises(HTTPException) as exc_info:
        asyncio.run(require_service_token("Bearer wrong-token"))
    assert exc_info.value.status_code == 401
    with pytest.raises(HTTPException) as exc_info:
        asyncio.run(require_service_token(None))
    assert exc_info.value.status_code == 401
