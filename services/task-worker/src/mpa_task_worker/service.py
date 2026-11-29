import secrets
from contextlib import asynccontextmanager
from typing import Annotated, Any

from dbos import DBOS, SetWorkflowID
from fastapi import Depends, FastAPI, Header, HTTPException
from pydantic import BaseModel, Field

from .config import get_settings
from .workflows import run_coding_task


class StartJobRequest(BaseModel):
    workflow_id: str = Field(min_length=1, max_length=160, pattern=r"^[A-Za-z0-9_-]+$")
    payload: dict[str, Any]


class CancelJobRequest(BaseModel):
    workflow_id: str = Field(min_length=1, max_length=160, pattern=r"^[A-Za-z0-9_-]+$")


@asynccontextmanager
async def lifespan(app: FastAPI):
    settings = get_settings()
    system_database_url = settings.dbos_system_database_url.get_secret_value()
    if not system_database_url:
        raise RuntimeError("MPA_DBOS_SYSTEM_DATABASE_URL is required.")
    DBOS(
        config={
            "name": "mpa-task-worker",
            "application_version": settings.dbos_application_version,
            "executor_id": "mpa-task-worker",
            "system_database_url": system_database_url,
            "dbos_system_schema": settings.dbos_system_schema,
            "max_executor_threads": 2,
            "sys_db_pool_size": 4,
            "sys_db_polling_concurrency": 2,
            "log_level": "INFO",
        }
    )
    DBOS.launch()
    await DBOS.register_queue_async(
        "mpa-coding-tasks",
        global_concurrency=settings.worker_concurrency,
        worker_concurrency=settings.worker_concurrency,
        polling_interval_sec=1.0,
    )
    app.state.dbos_ready = True
    try:
        yield
    finally:
        app.state.dbos_ready = False
        DBOS.destroy(workflow_completion_timeout_sec=10)


app = FastAPI(title="M_P_A Durable Task Dispatcher", version="0.3.0", lifespan=lifespan)


async def require_service_token(
    authorization: Annotated[str | None, Header()] = None,
) -> str:
    configured = get_settings().api_token.get_secret_value()
    scheme, separator, supplied = (authorization or "").partition(" ")
    if (
        not configured
        or not separator
        or scheme.lower() != "bearer"
        or not secrets.compare_digest(supplied, configured)
    ):
        raise HTTPException(
            status_code=401,
            detail="Missing or invalid service token",
            headers={"WWW-Authenticate": "Bearer"},
        )
    return "service"


@app.get("/healthz")
async def healthz():
    if not getattr(app.state, "dbos_ready", False):
        raise HTTPException(status_code=503, detail="DBOS runtime is not ready")
    settings = get_settings()
    return {
        "status": "ok",
        "durable_engine": "dbos",
        "storage": "postgresql",
        "model_provider": "openrouter",
        "model": settings.openhands_llm_model,
        "model_configured": bool(settings.openhands_llm_api_key.get_secret_value()),
        "github_app_configured": bool(
            settings.github_app_id.strip()
            and settings.github_app_installation_id.strip()
            and settings.github_app_private_key.get_secret_value()
        ),
        "worker_concurrency": settings.worker_concurrency,
    }


@app.post("/internal/jobs/start")
async def start_job(
    request: StartJobRequest,
    _identity: Annotated[str, Depends(require_service_token)],
):
    try:
        with SetWorkflowID(request.workflow_id):
            await DBOS.enqueue_workflow_async(
                "mpa-coding-tasks", run_coding_task, request.payload
            )
        return {"workflow_id": request.workflow_id, "status": "queued"}
    except Exception as exc:
        raise HTTPException(
            status_code=503, detail="DBOS did not accept the workflow"
        ) from exc


@app.post("/internal/jobs/cancel")
async def cancel_job(
    request: CancelJobRequest,
    _identity: Annotated[str, Depends(require_service_token)],
):
    try:
        await DBOS.cancel_workflow_async(request.workflow_id)
    except Exception as exc:
        raise HTTPException(
            status_code=503, detail="DBOS could not cancel the workflow"
        ) from exc
    return {"workflow_id": request.workflow_id, "status": "cancel_requested"}
