import secrets
from contextlib import asynccontextmanager
from typing import Annotated, Any, Literal

from dbos import DBOS, PropagateOtelContext, SetWorkflowID
from fastapi import Depends, FastAPI, Header, HTTPException
from pydantic import BaseModel, Field

from .config import get_settings
from .kaggle_hf import (
    ExternalToolError,
    external_integrations_status,
    hf_create_bucket,
    hf_list_bucket,
    hf_sync_project_path,
    kaggle_kernel_logs,
    kaggle_kernel_output,
    kaggle_kernel_pull,
    kaggle_kernel_status,
    kaggle_list_my_kernels,
    kaggle_push_kernel,
)
from .workflows import run_coding_task
from .observability import configure_observability, shutdown_observability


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
            "enable_otlp": tracing_provider is not None,
            "otel_attribute_format": "semconv",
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
        shutdown_observability(tracing_provider)


app = FastAPI(title="M_P_A Durable Task Dispatcher", version="0.3.0", lifespan=lifespan)
tracing_provider = configure_observability(app, "mpa-task-worker")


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
        "model_provider": "user_selectable",
        "model": None,
        "model_configured": bool(
            settings.openrouter_api_key.get_secret_value()
            or settings.gemini_api_key.get_secret_value()
            or settings.groq_api_key.get_secret_value()
            or settings.hf_token.get_secret_value()
            or settings.openhands_llm_api_key.get_secret_value()
        ),
        "model_providers": {
            "openrouter": bool(settings.openrouter_api_key.get_secret_value() or settings.openhands_llm_api_key.get_secret_value()),
            "gemini": bool(settings.gemini_api_key.get_secret_value()),
            "groq": bool(settings.groq_api_key.get_secret_value()),
            "huggingface": bool(settings.hf_token.get_secret_value()),
        },
        "github_app_configured": bool(
            settings.github_app_id.strip()
            and settings.github_app_installation_id.strip()
            and (
                settings.github_app_private_key.get_secret_value().strip()
                or (
                    settings.github_app_private_key_path is not None
                    and settings.github_app_private_key_path.is_file()
                )
            )
        ),
        "worker_concurrency": settings.worker_concurrency,
    }


@app.post("/internal/jobs/start")
async def start_job(
    request: StartJobRequest,
    _identity: Annotated[str, Depends(require_service_token)],
):
    try:
        # DBOS persists only W3C trace context in workflow metadata. It does not
        # add trace baggage to the user payload and survives queue/recovery hops.
        with PropagateOtelContext(), SetWorkflowID(request.workflow_id):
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


class KagglePushRequest(BaseModel):
    project_slug: str = Field(min_length=1, max_length=80, pattern=r"^[a-z0-9][a-z0-9_-]{0,79}$")
    notebook_path: str = Field(min_length=1, max_length=240)
    accelerator: str | None = Field(default=None, max_length=40)
    timeout_seconds: int = Field(default=3600, ge=60, le=21600)
    save_only: bool = False


class KaggleKernelRequest(BaseModel):
    kernel_ref: str = Field(min_length=3, max_length=200)


class KaggleKernelFileRequest(KaggleKernelRequest):
    project_slug: str = Field(min_length=1, max_length=80, pattern=r"^[a-z0-9][a-z0-9_-]{0,79}$")
    destination_path: str = Field(min_length=1, max_length=240)


class HFBucketRequest(BaseModel):
    bucket_ref: str = Field(min_length=3, max_length=205)
    recursive: bool = True


class HFListBucketRequest(HFBucketRequest):
    recursive: bool = True


class HFSyncRequest(BaseModel):
    project_slug: str = Field(min_length=1, max_length=80, pattern=r"^[a-z0-9][a-z0-9_-]{0,79}$")
    local_path: str = Field(min_length=1, max_length=240)
    bucket_uri: str = Field(min_length=20, max_length=500)
    direction: Literal["upload", "download"] = "upload"
    dry_run: bool = True


async def _external_operation(operation):
    try:
        return await operation
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    except (ExternalToolError, RuntimeError) as exc:
        raise HTTPException(status_code=503, detail=str(exc)[:1000]) from exc


@app.get("/internal/integrations/status")
async def integrations_status(
    _identity: Annotated[str, Depends(require_service_token)],
):
    return external_integrations_status()


@app.post("/internal/integrations/kaggle/kernels/list")
async def list_kaggle_kernels(
    limit: int = 20,
    _identity: str = Depends(require_service_token),
):
    return await _external_operation(kaggle_list_my_kernels(limit))


@app.post("/internal/integrations/kaggle/kernels/push")
async def push_kaggle_kernel(
    request: KagglePushRequest,
    _identity: Annotated[str, Depends(require_service_token)],
):
    return await _external_operation(
        kaggle_push_kernel(
            request.project_slug,
            request.notebook_path,
            accelerator=request.accelerator,
            timeout_seconds=request.timeout_seconds,
            save_only=request.save_only,
        )
    )


@app.post("/internal/integrations/kaggle/kernels/status")
async def get_kaggle_kernel_status(
    request: KaggleKernelRequest,
    _identity: Annotated[str, Depends(require_service_token)],
):
    return await _external_operation(kaggle_kernel_status(request.kernel_ref))


@app.post("/internal/integrations/kaggle/kernels/logs")
async def get_kaggle_kernel_logs(
    request: KaggleKernelRequest,
    _identity: Annotated[str, Depends(require_service_token)],
):
    return await _external_operation(kaggle_kernel_logs(request.kernel_ref))


@app.post("/internal/integrations/kaggle/kernels/output")
async def download_kaggle_kernel_output(
    request: KaggleKernelFileRequest,
    _identity: Annotated[str, Depends(require_service_token)],
):
    return await _external_operation(
        kaggle_kernel_output(
            request.project_slug, request.kernel_ref, request.destination_path
        )
    )


@app.post("/internal/integrations/kaggle/kernels/pull")
async def pull_kaggle_kernel_source(
    request: KaggleKernelFileRequest,
    _identity: Annotated[str, Depends(require_service_token)],
):
    return await _external_operation(
        kaggle_kernel_pull(
            request.project_slug, request.kernel_ref, request.destination_path
        )
    )


@app.post("/internal/integrations/huggingface/buckets/create")
async def create_hf_bucket(
    request: HFListBucketRequest,
    _identity: Annotated[str, Depends(require_service_token)],
):
    return await _external_operation(hf_create_bucket(request.bucket_ref))


@app.post("/internal/integrations/huggingface/buckets/list")
async def list_hf_bucket(
    request: HFListBucketRequest,
    recursive: bool = True,
    _identity: str = Depends(require_service_token),
):
    return await _external_operation(hf_list_bucket(request.bucket_ref, request.recursive))


@app.post("/internal/integrations/huggingface/buckets/sync")
async def sync_hf_bucket(
    request: HFSyncRequest,
    _identity: Annotated[str, Depends(require_service_token)],
):
    return await _external_operation(
        hf_sync_project_path(
            request.project_slug,
            request.local_path,
            request.bucket_uri,
            direction=request.direction,
            dry_run=request.dry_run,
        )
    )
