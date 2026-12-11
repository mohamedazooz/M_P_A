import asyncio
import hashlib
import json
from collections.abc import AsyncIterator
from typing import Annotated
from uuid import UUID, uuid4

from fastapi import APIRouter, Depends, Header, HTTPException, Query, Request, status
from fastapi.responses import StreamingResponse
from sqlalchemy import func, or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from .auth import require_api_token, require_authenticated_read, require_authenticated_write
from .database import SessionLocal, get_db_session
from .config import get_settings
from .models import Project, ProjectMemory, ProjectPlan, Task, TaskEvent
from .model_roles import get_model_role
from .schemas import ProjectCreate, ProjectMemoryCreate, ProjectMemoryView, ProjectView, TaskCreate, TaskEventCreate, TaskEventView, TaskView
from .queue_client import cancel_task_job, start_task_job

router = APIRouter()


def _task_view(task: Task, project: Project) -> TaskView:
    return TaskView(
        id=task.id,
        project_slug=project.slug,
        task_type=task.task_type,
        prompt=task.prompt,
        base_commit=task.base_commit,
        status=task.status,
        workflow_id=task.workflow_id,
        result=task.result,
        error=task.error,
        created_at=task.created_at,
        updated_at=task.updated_at,
    )


def _valid_idempotency_key(value: str) -> bool:
    return (
        1 <= len(value) <= 255
        and all(0x21 <= ord(char) <= 0x7E for char in value)
    )


async def _dispatch_task(task: Task, project: Project, session: AsyncSession) -> None:
    payload = {
        "task_id": str(task.id),
        "project_slug": project.slug,
        "repository_url": project.repository_url,
        "default_branch": project.default_branch,
        "base_commit": task.base_commit,
        "task_type": task.task_type,
        "prompt": task.prompt,
    }
    coding_role = await get_model_role(session, "coding")
    if not coding_role.provider or not coding_role.model:
        raise HTTPException(status_code=409, detail="Choose a provider and model for the Coding role in Settings before starting a coding task.")
    provider_settings = get_settings()
    if coding_role.provider == "openrouter" and not provider_settings.openrouter_api_key.get_secret_value():
        raise HTTPException(status_code=503, detail="OPENROUTER_API_KEY is not configured on the server.")
    if coding_role.provider == "gemini" and not provider_settings.gemini_api_key.get_secret_value():
        raise HTTPException(status_code=503, detail="GEMINI_API_KEY is not configured on the server.")
    if coding_role.provider == "groq" and not provider_settings.groq_api_key.get_secret_value():
        raise HTTPException(status_code=503, detail="GROQ_API_KEY is not configured on the server.")
    if coding_role.provider == "huggingface" and not provider_settings.hf_token.get_secret_value():
        raise HTTPException(status_code=503, detail="HF_TOKEN is not configured on the server.")
    payload["llm_model"] = coding_role.model
    payload["reasoning_effort"] = coding_role.reasoning_effort
    payload["llm_provider"] = coding_role.provider
    if coding_role.provider == "openrouter" and coding_role.model.endswith(":free"):
        session.add(
            TaskEvent(
                task_id=task.id,
                event_type="task.rate_limit_risk",
                payload={
                    "provider": coding_role.provider,
                    "model": coding_role.model,
                    "message": "The Coding role uses a free-tier OpenRouter model; expect provider rate limits and degraded quality under load.",
                },
            )
        )
    try:
        await start_task_job(payload, task.workflow_id)
        task.status = "queued"
        task.error = None
        session.add(
            TaskEvent(
                task_id=task.id,
                event_type="task.queued",
                payload={"workflow_id": task.workflow_id},
            )
        )
    except Exception:
        task.status = "dispatch_failed"
        task.error = {
            "code": "task_queue_unavailable",
            "message": "The durable task queue did not accept this task.",
        }
        session.add(
            TaskEvent(
                task_id=task.id,
                event_type="task.dispatch_failed",
                payload=task.error,
            )
        )
    await session.commit()
    await session.refresh(task)


@router.post("/v1/projects", response_model=ProjectView, status_code=status.HTTP_201_CREATED)
async def create_project(
    payload: ProjectCreate,
    _identity: Annotated[str, Depends(require_authenticated_write)],
    session: Annotated[AsyncSession, Depends(get_db_session)],
) -> Project:
    existing = await session.scalar(select(Project).where(Project.slug == payload.slug))
    if existing:
        raise HTTPException(status_code=409, detail="Project slug already exists")
    project = Project(
        slug=payload.slug,
        name=payload.name,
        repository_url=payload.repository_url,
        default_branch=payload.default_branch,
    )
    session.add(project)
    await session.commit()
    await session.refresh(project)
    return project


@router.get("/v1/projects", response_model=list[ProjectView])
async def list_projects(
    _identity: Annotated[str, Depends(require_authenticated_read)],
    session: Annotated[AsyncSession, Depends(get_db_session)],
) -> list[Project]:
    result = await session.scalars(select(Project).where(Project.enabled.is_(True)).order_by(Project.slug))
    return list(result.all())


@router.post(
    "/v1/projects/{project_slug}/memory",
    response_model=ProjectMemoryView,
    status_code=status.HTTP_201_CREATED,
)
async def save_project_memory(
    project_slug: str,
    payload: ProjectMemoryCreate,
    _identity: Annotated[str, Depends(require_authenticated_write)],
    session: Annotated[AsyncSession, Depends(get_db_session)],
) -> ProjectMemory:
    project = await session.scalar(
        select(Project).where(Project.slug == project_slug, Project.enabled.is_(True))
    )
    if project is None:
        raise HTTPException(status_code=404, detail="Project not found")
    memory = ProjectMemory(
        project_id=project.id,
        memory_type=payload.memory_type,
        title=payload.title.strip(),
        content=payload.content.strip(),
        tags=payload.tags,
        source=payload.source,
        confidence=payload.confidence,
    )
    session.add(memory)
    await session.commit()
    await session.refresh(memory)
    return memory


@router.get(
    "/v1/projects/{project_slug}/memory",
    response_model=list[ProjectMemoryView],
)
async def get_project_memory(
    project_slug: str,
    _identity: Annotated[str, Depends(require_authenticated_read)],
    session: Annotated[AsyncSession, Depends(get_db_session)],
    query: Annotated[str | None, Query(max_length=200)] = None,
    limit: Annotated[int, Query(ge=1, le=100)] = 20,
) -> list[ProjectMemory]:
    project = await session.scalar(
        select(Project).where(Project.slug == project_slug, Project.enabled.is_(True))
    )
    if project is None:
        raise HTTPException(status_code=404, detail="Project not found")

    statement = select(ProjectMemory).where(ProjectMemory.project_id == project.id)
    if query and query.strip():
        term = query.strip()
        if session.get_bind().dialect.name == "postgresql":
            search_document = (
                func.coalesce(ProjectMemory.title, "")
                + " "
                + func.coalesce(ProjectMemory.content, "")
            )
            search_vector = func.to_tsvector("simple", search_document)
            statement = statement.where(
                search_vector.op("@@")(func.plainto_tsquery("simple", term))
            )
        else:
            pattern = "%" + term + "%"
            statement = statement.where(
                or_(
                    ProjectMemory.title.ilike(pattern),
                    ProjectMemory.content.ilike(pattern),
                )
            )
    result = await session.scalars(
        statement.order_by(ProjectMemory.updated_at.desc()).limit(limit)
    )
    return list(result.all())


@router.post("/v1/tasks", response_model=TaskView, status_code=status.HTTP_202_ACCEPTED)
async def create_task(
    payload: TaskCreate,
    _identity: Annotated[str, Depends(require_authenticated_write)],
    idempotency_key: Annotated[str, Header(alias="Idempotency-Key")],
    session: Annotated[AsyncSession, Depends(get_db_session)],
) -> TaskView:
    if not _valid_idempotency_key(idempotency_key):
        raise HTTPException(status_code=400, detail="Invalid Idempotency-Key")

    request_hash = hashlib.sha256(payload.model_dump_json().encode("utf-8")).hexdigest()
    existing = await session.scalar(
        select(Task).where(Task.idempotency_key == idempotency_key)
    )
    if existing:
        if existing.request_hash != request_hash:
            raise HTTPException(
                status_code=409,
                detail="Idempotency-Key was already used for a different request",
            )
        project = await session.get(Project, existing.project_id)
        if project is None:
            raise HTTPException(status_code=409, detail="Task project no longer exists")
        if existing.status in {"dispatch_failed", "dispatching"}:
            await _dispatch_task(existing, project, session)
        return _task_view(existing, project)

    project = await session.scalar(
        select(Project).where(
            Project.slug == payload.project_slug,
            Project.enabled.is_(True),
        )
    )
    if project is None:
        raise HTTPException(status_code=404, detail="Enabled project not found")

    task_id = uuid4()
    task = Task(
        id=task_id,
        project_id=project.id,
        task_type=payload.task_type,
        prompt=payload.prompt,
        base_commit=payload.base_commit,
        status="dispatching",
        idempotency_key=idempotency_key,
        request_hash=request_hash,
        workflow_id="mpa-task-" + str(task_id),
    )
    session.add(task)
    session.add(
        TaskEvent(
            task_id=task_id,
            event_type="task.created",
            payload={"project_slug": project.slug, "task_type": payload.task_type},
        )
    )
    try:
        await session.commit()
    except IntegrityError:
        # Two identical requests can race past the SELECT above. The unique
        # constraint keeps a single task; resolve the loser to that task
        # instead of surfacing a 500 to the client.
        await session.rollback()
        existing = await session.scalar(
            select(Task).where(Task.idempotency_key == idempotency_key)
        )
        if existing is None:
            raise HTTPException(status_code=409, detail="Task creation conflicted; retry the request.")
        if existing.request_hash != request_hash:
            raise HTTPException(
                status_code=409,
                detail="Idempotency-Key was already used for a different request",
            )
        project = await session.get(Project, existing.project_id)
        if project is None:
            raise HTTPException(status_code=409, detail="Task project no longer exists")
        if existing.status in {"dispatch_failed", "dispatching"}:
            await _dispatch_task(existing, project, session)
        return _task_view(existing, project)
    await session.refresh(task)
    await _dispatch_task(task, project, session)
    return _task_view(task, project)


@router.get("/v1/tasks", response_model=list[TaskView])
async def list_tasks(
    _identity: Annotated[str, Depends(require_authenticated_read)],
    session: Annotated[AsyncSession, Depends(get_db_session)],
    limit: Annotated[int, Query(ge=1, le=100)] = 30,
) -> list[TaskView]:
    rows = await session.execute(
        select(Task, Project)
        .join(Project, Task.project_id == Project.id)
        .order_by(Task.created_at.desc())
        .limit(limit)
    )
    return [_task_view(task, project) for task, project in rows.all()]


@router.get("/v1/tasks/{task_id}", response_model=TaskView)
async def get_task(
    task_id: UUID,
    _identity: Annotated[str, Depends(require_authenticated_read)],
    session: Annotated[AsyncSession, Depends(get_db_session)],
) -> TaskView:
    row = await session.execute(
        select(Task, Project)
        .join(Project, Task.project_id == Project.id)
        .where(Task.id == task_id)
    )
    found = row.first()
    if found is None:
        raise HTTPException(status_code=404, detail="Task not found")
    return _task_view(found[0], found[1])


@router.get("/v1/tasks/{task_id}/artifact")
async def get_task_artifact(
    task_id: UUID,
    _identity: Annotated[str, Depends(require_authenticated_read)],
    session: Annotated[AsyncSession, Depends(get_db_session)],
) -> dict:
    row = await session.execute(
        select(Task, Project)
        .join(Project, Task.project_id == Project.id)
        .where(Task.id == task_id)
    )
    found = row.first()
    if found is None:
        raise HTTPException(status_code=404, detail="Task not found")
    task, project = found
    root = get_settings().artifacts_root.resolve()
    artifact_path = (root / project.slug / (str(task.id) + ".json")).resolve()
    if root not in artifact_path.parents:
        raise HTTPException(status_code=400, detail="Invalid artifact path")
    if not artifact_path.is_file():
        raise HTTPException(status_code=404, detail="Task artifact is not available yet")
    if artifact_path.stat().st_size > 12 * 1024 * 1024:
        raise HTTPException(status_code=413, detail="Task artifact exceeds the read limit")
    try:
        artifact = json.loads(await asyncio.to_thread(artifact_path.read_text, encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise HTTPException(status_code=500, detail="Unable to read task artifact") from exc
    if not isinstance(artifact, dict) or str(artifact.get("task_id")) != str(task.id):
        raise HTTPException(status_code=500, detail="Task artifact failed integrity validation")
    return artifact

@router.get("/v1/tasks/{task_id}/events/recent", response_model=list[TaskEventView])
async def list_recent_task_events(
    task_id: UUID,
    _identity: Annotated[str, Depends(require_authenticated_read)],
    session: Annotated[AsyncSession, Depends(get_db_session)],
    after_id: Annotated[int, Query(ge=0)] = 0,
    limit: Annotated[int, Query(ge=1, le=100)] = 50,
) -> list[TaskEvent]:
    task = await session.get(Task, task_id)
    if task is None:
        raise HTTPException(status_code=404, detail="Task not found")
    events = await session.scalars(
        select(TaskEvent)
        .where(TaskEvent.task_id == task_id, TaskEvent.id > after_id)
        .order_by(TaskEvent.id)
        .limit(limit)
    )
    return list(events.all())


@router.get("/v1/tasks/{task_id}/events")
async def stream_task_events(
    task_id: UUID,
    request: Request,
    _identity: Annotated[str, Depends(require_authenticated_read)],
    after_id: Annotated[int, Query(ge=0)] = 0,
) -> StreamingResponse:
    async with SessionLocal() as session:
        task = await session.get(Task, task_id)
    if task is None:
        raise HTTPException(status_code=404, detail="Task not found")

    async def event_stream() -> AsyncIterator[str]:
        last_id = after_id
        while True:
            if await request.is_disconnected():
                break
            async with SessionLocal() as session:
                task_row = await session.get(Task, task_id)
                events = await session.scalars(
                    select(TaskEvent)
                    .where(TaskEvent.task_id == task_id, TaskEvent.id > last_id)
                    .order_by(TaskEvent.id)
                    .limit(100)
                )
                new_events = list(events.all())
            for event in new_events:
                data = json.dumps(event.payload, separators=(",", ":"), default=str)
                yield f"id: {event.id}\nevent: {event.event_type}\ndata: {data}\n\n"
                last_id = event.id
            if task_row is None or (
                task_row.status in {"completed", "failed", "cancelled", "dispatch_failed"}
                and not new_events
            ):
                break
            yield ": keep-alive\n\n"
            # 2s keeps the UI responsive while halving database polling load on
            # the small VPS (each open stream costs two queries per tick).
            await asyncio.sleep(2)

    return StreamingResponse(
        event_stream(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )


@router.post("/v1/tasks/{task_id}/cancel")
async def cancel_task(
    task_id: UUID,
    _identity: Annotated[str, Depends(require_authenticated_write)],
    session: Annotated[AsyncSession, Depends(get_db_session)],
) -> dict[str, str]:
    task = await session.get(Task, task_id)
    if task is None:
        raise HTTPException(status_code=404, detail="Task not found")
    if task.status in {"completed", "failed", "cancelled", "dispatch_failed"}:
        raise HTTPException(status_code=409, detail="Task is already terminal")
    try:
        await cancel_task_job(task.workflow_id)
    except Exception as exc:
        raise HTTPException(status_code=502, detail="The task queue could not cancel the job") from exc
    if task.status == "queued":
        task.status = "cancelled"
        event_type = "task.cancelled"
        event_payload = {"message": "Workflow cancelled before the coding activity started."}
    else:
        task.status = "cancel_requested"
        event_type = "task.cancel_requested"
        event_payload = {}
    session.add(
        TaskEvent(task_id=task.id, event_type=event_type, payload=event_payload)
    )
    await session.commit()
    return {"task_id": str(task.id), "status": task.status}


@router.post("/internal/tasks/{task_id}/events", status_code=status.HTTP_202_ACCEPTED)
async def append_internal_task_event(
    task_id: UUID,
    payload: TaskEventCreate,
    _identity: Annotated[str, Depends(require_api_token)],
    session: Annotated[AsyncSession, Depends(get_db_session)],
) -> dict[str, str]:
    task = await session.get(Task, task_id)
    if task is None:
        raise HTTPException(status_code=404, detail="Task not found")

    status_by_event = {
        "task.started": "running",
        "task.awaiting_approval": "awaiting_approval",
        "task.completed": "completed",
        "task.failed": "failed",
        "task.cancelled": "cancelled",
    }
    next_status = status_by_event.get(payload.event_type)
    if next_status:
        task.status = next_status
    if payload.event_type == "task.completed":
        task.result = payload.payload
        task.error = None
    elif payload.event_type == "task.failed":
        task.error = payload.payload

    linked_plan = await session.scalar(
        select(ProjectPlan).where(ProjectPlan.execution_task_id == str(task.id))
    )
    if linked_plan is not None:
        if payload.event_type == "task.completed":
            linked_plan.status = "completed"
        elif payload.event_type == "task.failed":
            linked_plan.status = "failed"
        elif payload.event_type == "task.cancelled":
            linked_plan.status = "cancelled"

    session.add(
        TaskEvent(
            task_id=task.id,
            event_type=payload.event_type,
            payload=payload.payload,
        )
    )
    await session.commit()
    return {"task_id": str(task.id), "status": task.status}
