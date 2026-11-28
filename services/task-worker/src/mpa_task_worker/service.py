import asyncio
import secrets
from contextlib import asynccontextmanager
from typing import Annotated, Any

from fastapi import Depends, FastAPI, Header, HTTPException, status
from pydantic import BaseModel, Field
from temporalio.client import Client
from temporalio.worker import Worker

from .activities import execute_coding_task, report_task_cancelled, report_task_failed
from .config import get_settings
from .workflows import MpaTaskWorkflow


class StartWorkflowRequest(BaseModel):
    workflow_id: str = Field(min_length=1, max_length=160, pattern=r"^[A-Za-z0-9_-]+$")
    payload: dict[str, Any]


class CancelWorkflowRequest(BaseModel):
    workflow_id: str = Field(min_length=1, max_length=160, pattern=r"^[A-Za-z0-9_-]+$")


class TemporalRuntime:
    def __init__(self) -> None:
        self.client: Client | None = None
        self.lock = asyncio.Lock()
        self.worker_task: asyncio.Task | None = None

    async def get_client(self) -> Client:
        async with self.lock:
            if self.client is None:
                settings = get_settings()
                api_key = settings.temporal_api_key.get_secret_value()
                self.client = await Client.connect(
                    settings.temporal_address,
                    namespace=settings.temporal_namespace,
                    api_key=api_key or None,
                )
            return self.client

    async def run_worker(self) -> None:
        settings = get_settings()
        while True:
            try:
                client = await self.get_client()
                worker = Worker(
                    client,
                    task_queue=settings.temporal_task_queue,
                    workflows=[MpaTaskWorkflow],
                    activities=[
                        execute_coding_task,
                        report_task_failed,
                        report_task_cancelled,
                    ],
                    max_concurrent_activities=1,
                    max_concurrent_workflow_tasks=10,
                )
                await worker.run()
            except asyncio.CancelledError:
                raise
            except Exception:
                async with self.lock:
                    self.client = None
                await asyncio.sleep(5)


runtime = TemporalRuntime()


async def require_service_token(
    authorization: Annotated[str | None, Header(default=None)],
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
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Missing or invalid service token",
            headers={"WWW-Authenticate": "Bearer"},
        )
    return "service"


@asynccontextmanager
async def lifespan(_app: FastAPI):
    runtime.worker_task = asyncio.create_task(runtime.run_worker())
    yield
    if runtime.worker_task:
        runtime.worker_task.cancel()
        try:
            await runtime.worker_task
        except asyncio.CancelledError:
            pass


app = FastAPI(
    title="M_P_A Task Dispatcher",
    version="0.1.0",
    lifespan=lifespan,
)


@app.get("/healthz")
async def healthz() -> dict[str, str | bool]:
    return {
        "status": "ok",
        "temporal_connected": runtime.client is not None,
        "worker_running": runtime.worker_task is not None and not runtime.worker_task.done(),
    }


@app.post("/internal/workflows/start")
async def start_workflow(
    payload: StartWorkflowRequest,
    _identity: Annotated[str, Depends(require_service_token)],
) -> dict[str, str]:
    try:
        client = await runtime.get_client()
        settings = get_settings()
        await client.start_workflow(
            MpaTaskWorkflow.run,
            payload.payload,
            id=payload.workflow_id,
            task_queue=settings.temporal_task_queue,
        )
        return {"workflow_id": payload.workflow_id, "status": "started"}
    except Exception as exc:
        if exc.__class__.__name__ == "WorkflowAlreadyStartedError":
            return {"workflow_id": payload.workflow_id, "status": "already_started"}
        raise HTTPException(
            status_code=503,
            detail="Temporal did not accept the workflow",
        ) from exc


@app.post("/internal/workflows/cancel")
async def cancel_workflow(
    payload: CancelWorkflowRequest,
    _identity: Annotated[str, Depends(require_service_token)],
) -> dict[str, str]:
    try:
        client = await runtime.get_client()
        handle = client.get_workflow_handle(payload.workflow_id)
        await handle.cancel()
    except Exception as exc:
        raise HTTPException(
            status_code=503,
            detail="Temporal could not cancel the workflow",
        ) from exc
    return {"workflow_id": payload.workflow_id, "status": "cancel_requested"}
