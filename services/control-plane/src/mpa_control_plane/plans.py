import hashlib
import json
from typing import Annotated
from uuid import UUID, uuid4

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from .auth import require_authenticated_read, require_authenticated_write
from .database import get_db_session
from .config import get_settings
from .models import Project, ProjectPlan, Task
from .schemas import PlanItemStatusUpdate, ProjectPlanCreate
from .tasks import _dispatch_task

router = APIRouter()


def _view(plan: ProjectPlan, project: Project) -> dict:
    return {
        "id": str(plan.id),
        "project_slug": project.slug,
        "title": plan.title,
        "summary": plan.summary,
        "research_summary": plan.research_summary,
        "references": plan.references or [],
        "items": plan.plan_items or [],
        "status": plan.status,
        "execution_task_id": plan.execution_task_id,
        "created_at": plan.created_at.isoformat() if plan.created_at else None,
        "updated_at": plan.updated_at.isoformat() if plan.updated_at else None,
    }


@router.post("/v1/projects/{project_slug}/plans", status_code=status.HTTP_201_CREATED)
async def create_project_plan(
    project_slug: str,
    payload: ProjectPlanCreate,
    _identity: Annotated[str, Depends(require_authenticated_write)],
    session: Annotated[AsyncSession, Depends(get_db_session)],
) -> dict:
    project = await session.scalar(
        select(Project).where(Project.slug == project_slug, Project.enabled.is_(True))
    )
    if project is None:
        raise HTTPException(status_code=404, detail="Enabled project not found")
    plan = ProjectPlan(
        project_id=project.id,
        title=payload.title,
        summary=payload.summary,
        research_summary=payload.research_summary,
        references=payload.references,
        plan_items=[
            {
                "id": str(uuid4()),
                **item.model_dump(),
                "status": "todo",
            }
            for item in payload.items
        ],
        status="draft",
    )
    session.add(plan)
    await session.commit()
    await session.refresh(plan)
    return _view(plan, project)


@router.get("/v1/projects/{project_slug}/plans")
async def list_project_plans(
    project_slug: str,
    _identity: Annotated[str, Depends(require_authenticated_read)],
    session: Annotated[AsyncSession, Depends(get_db_session)],
) -> list[dict]:
    project = await session.scalar(
        select(Project).where(Project.slug == project_slug, Project.enabled.is_(True))
    )
    if project is None:
        raise HTTPException(status_code=404, detail="Project not found")
    result = await session.scalars(
        select(ProjectPlan)
        .where(ProjectPlan.project_id == project.id)
        .order_by(ProjectPlan.updated_at.desc())
        .limit(50)
    )
    return [_view(plan, project) for plan in result.all()]


@router.get("/v1/plans/{plan_id}")
async def get_project_plan(
    plan_id: UUID,
    _identity: Annotated[str, Depends(require_authenticated_read)],
    session: Annotated[AsyncSession, Depends(get_db_session)],
) -> dict:
    row = await session.execute(
        select(ProjectPlan, Project)
        .join(Project, Project.id == ProjectPlan.project_id)
        .where(ProjectPlan.id == plan_id)
    )
    found = row.one_or_none()
    if found is None:
        raise HTTPException(status_code=404, detail="Plan not found")
    return _view(found[0], found[1])


@router.post("/v1/plans/{plan_id}/approve")
async def approve_project_plan(
    plan_id: UUID,
    _identity: Annotated[str, Depends(require_authenticated_write)],
    session: Annotated[AsyncSession, Depends(get_db_session)],
) -> dict:
    row = await session.execute(
        select(ProjectPlan, Project)
        .join(Project, Project.id == ProjectPlan.project_id)
        .where(ProjectPlan.id == plan_id)
    )
    found = row.one_or_none()
    if found is None:
        raise HTTPException(status_code=404, detail="Plan not found")
    plan, project = found
    if plan.status not in {"draft", "approved"}:
        raise HTTPException(status_code=409, detail="Only draft plans can be approved")
    plan.status = "approved"
    await session.commit()
    await session.refresh(plan)
    return _view(plan, project)


@router.patch("/v1/plans/{plan_id}/items/{item_id}")
async def update_plan_item(
    plan_id: UUID,
    item_id: str,
    payload: PlanItemStatusUpdate,
    _identity: Annotated[str, Depends(require_authenticated_write)],
    session: Annotated[AsyncSession, Depends(get_db_session)],
) -> dict:
    row = await session.execute(
        select(ProjectPlan, Project)
        .join(Project, Project.id == ProjectPlan.project_id)
        .where(ProjectPlan.id == plan_id)
    )
    found = row.one_or_none()
    if found is None:
        raise HTTPException(status_code=404, detail="Plan not found")
    plan, project = found
    items = [dict(item) for item in (plan.plan_items or [])]
    target = next((item for item in items if item.get("id") == item_id), None)
    if target is None:
        raise HTTPException(status_code=404, detail="Plan item not found")
    target["status"] = payload.status
    plan.plan_items = items
    await session.commit()
    await session.refresh(plan)
    return _view(plan, project)


@router.post("/v1/plans/{plan_id}/execute", status_code=status.HTTP_202_ACCEPTED)
async def execute_project_plan(
    plan_id: UUID,
    _identity: Annotated[str, Depends(require_authenticated_write)],
    session: Annotated[AsyncSession, Depends(get_db_session)],
) -> dict:
    row = await session.execute(
        select(ProjectPlan, Project)
        .join(Project, Project.id == ProjectPlan.project_id)
        .where(ProjectPlan.id == plan_id)
    )
    found = row.one_or_none()
    if found is None:
        raise HTTPException(status_code=404, detail="Plan not found")
    plan, project = found
    autonomy_mode = get_settings().autonomy_mode
    if plan.status == "draft" and autonomy_mode != "continuous":
        raise HTTPException(status_code=409, detail="Approve the plan before execution")
    if plan.status == "draft" and autonomy_mode == "continuous":
        plan.status = "approved"
    if plan.execution_task_id:
        task = await session.get(Task, UUID(plan.execution_task_id))
        if task:
            if task.status in {"dispatch_failed", "dispatching"}:
                await _dispatch_task(task, project, session)
                await session.refresh(plan)
                await session.refresh(task)
            return {"plan": _view(plan, project), "task_id": str(task.id), "task_status": task.status}
    if plan.status not in {"approved", "executing"}:
        raise HTTPException(status_code=409, detail="This plan cannot be executed in its current state")

    items = plan.plan_items or []
    execution_prompt = (
        "Execute this project-scoped plan end-to-end under the configured autonomy mode. The owner explicitly requested continuous autonomy for routine project work. Preserve existing behavior, "
        "inspect the repository before editing, research official documentation and reputable open-source "
        "implementations where needed, follow project conventions, implement in small coherent steps, "
        "run focused tests and the full relevant test suite, review your own diff for correctness/security, "
        "and report evidence, changed files, test results, limitations, and remaining work. "
        "Do not merge or deploy. Do not delete user data, run destructive database operations, rotate credentials, change billing, open firewall/network access, or change production infrastructure without asking the owner first and presenting options. If blocked, report the error and propose multiple actionable fixes instead of silently bypassing it.\n\n"
        f"PLAN: {plan.title}\nSUMMARY: {plan.summary}\nRESEARCH: {plan.research_summary}\n"
        "REFERENCES:\n" + json.dumps(plan.references or [], ensure_ascii=False) +
        "\nTASKS:\n" + json.dumps(items, ensure_ascii=False, indent=2)
    )
    task_id = uuid4()
    idempotency_key = "approved-plan-" + str(plan.id)
    request_hash = hashlib.sha256(execution_prompt.encode("utf-8")).hexdigest()
    task = Task(
        id=task_id,
        project_id=project.id,
        task_type="coding",
        prompt=execution_prompt,
        base_commit=None,
        status="dispatching",
        idempotency_key=idempotency_key,
        request_hash=request_hash,
        workflow_id="mpa-task-" + str(task_id),
    )
    plan.status = "executing"
    plan.execution_task_id = str(task_id)
    session.add(task)
    try:
        await session.commit()
    except IntegrityError:
        # A concurrent execute call already created this plan's task.
        await session.rollback()
        row = await session.execute(
            select(ProjectPlan, Project)
            .join(Project, Project.id == ProjectPlan.project_id)
            .where(ProjectPlan.id == plan_id)
        )
        found = row.one_or_none()
        if found is None or not found[0].execution_task_id:
            raise HTTPException(status_code=409, detail="Plan execution conflicted; retry the request.")
        plan, project = found
        task = await session.get(Task, UUID(plan.execution_task_id))
        if task is None:
            raise HTTPException(status_code=409, detail="Plan execution conflicted; retry the request.")
        if task.status in {"dispatch_failed", "dispatching"}:
            await _dispatch_task(task, project, session)
            await session.refresh(plan)
            await session.refresh(task)
        return {"plan": _view(plan, project), "task_id": str(task.id), "task_status": task.status}
    await _dispatch_task(task, project, session)
    await session.refresh(plan)
    return {"plan": _view(plan, project), "task_id": str(task.id), "task_status": task.status}
