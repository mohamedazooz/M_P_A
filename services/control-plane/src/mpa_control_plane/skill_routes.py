from __future__ import annotations

from typing import Annotated, Literal

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from .auth import require_authenticated_read, require_authenticated_write
from .database import get_db_session
from .models import AgentSkill

router = APIRouter()


class SkillCreate(BaseModel):
    id: str = Field(min_length=2, max_length=64, pattern=r"^[a-z0-9][a-z0-9_-]{1,63}$")
    name: str = Field(min_length=1, max_length=120)
    description: str = Field(default="", max_length=500)
    instructions: str = Field(min_length=20, max_length=16000)
    mode: Literal["both", "chat", "plan_execute"] = "both"
    enabled: bool = True


class SkillUpdate(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    description: str = Field(default="", max_length=500)
    instructions: str = Field(min_length=20, max_length=16000)
    mode: Literal["both", "chat", "plan_execute"] = "both"
    enabled: bool = True


def skill_view(row: AgentSkill) -> dict:
    return {
        "id": row.id,
        "name": row.name,
        "description": row.description,
        "instructions": row.instructions,
        "mode": row.mode,
        "enabled": row.enabled,
        "updated_at": row.updated_at.isoformat() if row.updated_at else None,
    }


@router.get("/v1/skills", tags=["skills"])
async def list_skills(
    _identity: Annotated[str, Depends(require_authenticated_read)],
    session: Annotated[AsyncSession, Depends(get_db_session)],
) -> list[dict]:
    rows = await session.scalars(select(AgentSkill).order_by(AgentSkill.name))
    return [skill_view(row) for row in rows.all()]


@router.post("/v1/skills", tags=["skills"], status_code=201)
async def create_skill(
    payload: SkillCreate,
    _identity: Annotated[str, Depends(require_authenticated_write)],
    session: Annotated[AsyncSession, Depends(get_db_session)],
) -> dict:
    if await session.get(AgentSkill, payload.id):
        raise HTTPException(status_code=409, detail="Skill ID already exists")
    row = AgentSkill(**payload.model_dump())
    session.add(row)
    await session.commit()
    await session.refresh(row)
    return skill_view(row)


@router.put("/v1/skills/{skill_id}", tags=["skills"])
async def update_skill(
    skill_id: str,
    payload: SkillUpdate,
    _identity: Annotated[str, Depends(require_authenticated_write)],
    session: Annotated[AsyncSession, Depends(get_db_session)],
) -> dict:
    row = await session.get(AgentSkill, skill_id)
    if row is None:
        raise HTTPException(status_code=404, detail="Skill not found")
    for key, value in payload.model_dump().items():
        setattr(row, key, value)
    await session.commit()
    await session.refresh(row)
    return skill_view(row)


@router.delete("/v1/skills/{skill_id}", tags=["skills"])
async def delete_skill(
    skill_id: str,
    _identity: Annotated[str, Depends(require_authenticated_write)],
    session: Annotated[AsyncSession, Depends(get_db_session)],
) -> dict[str, str]:
    row = await session.get(AgentSkill, skill_id)
    if row is None:
        raise HTTPException(status_code=404, detail="Skill not found")
    await session.delete(row)
    await session.commit()
    return {"id": skill_id, "status": "deleted"}
