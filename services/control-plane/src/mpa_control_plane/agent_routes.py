from __future__ import annotations

from typing import Annotated, Literal

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from .auth import require_authenticated_read, require_authenticated_write
from .database import get_db_session
from .agent_profiles import (
    MODE_LABELS,
    agent_profile_view,
    ensure_agent_profiles,
    get_mode_agent,
    list_agent_profiles,
)
from .model_roles import ROLE_LABELS
from .models import AgentModeSetting, AgentProfile

router = APIRouter()
ModelRoleName = Literal["chat", "inspection", "planning", "coding", "review"]


class AgentModeUpdate(BaseModel):
    agent_id: str = Field(min_length=1, max_length=64)


class AgentProfileUpdate(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    description: str = Field(default="", max_length=500)
    instructions: str = Field(min_length=20, max_length=12_000)
    model_role: ModelRoleName
    enabled: bool | None = None


class AgentProfileCreate(BaseModel):
    id: str = Field(min_length=2, max_length=64, pattern=r"^[a-z0-9][a-z0-9_-]{1,63}$")
    name: str = Field(min_length=1, max_length=120)
    description: str = Field(default="", max_length=500)
    instructions: str = Field(min_length=20, max_length=12_000)
    model_role: ModelRoleName
    capabilities: list[str] = Field(default_factory=list, max_length=32)


@router.get("/v1/agents/config", tags=["agents"])
async def read_agent_configuration(
    _identity: Annotated[str, Depends(require_authenticated_read)],
    session: Annotated[AsyncSession, Depends(get_db_session)],
):
    await ensure_agent_profiles(session)
    profiles = await list_agent_profiles(session)
    modes = {}
    for mode in MODE_LABELS:
        setting, profile = await get_mode_agent(session, mode)
        modes[mode] = {
            "mode": mode,
            "label": MODE_LABELS[mode],
            "agent_id": setting.agent_id,
            "agent_name": profile.name,
        }
    return {
        "profiles": [agent_profile_view(profile) for profile in profiles],
        "modes": modes,
    }


@router.put("/v1/agents/modes/{mode}", tags=["agents"])
async def update_agent_mode(
    mode: str,
    payload: AgentModeUpdate,
    _identity: Annotated[str, Depends(require_authenticated_write)],
    session: Annotated[AsyncSession, Depends(get_db_session)],
):
    if mode not in MODE_LABELS:
        raise HTTPException(status_code=404, detail="Unknown agent mode")
    await ensure_agent_profiles(session)
    profile = await session.get(AgentProfile, payload.agent_id)
    if profile is None or not profile.enabled:
        raise HTTPException(status_code=422, detail="Selected agent profile is unavailable")
    setting = await session.get(AgentModeSetting, mode)
    if setting is None:
        setting = AgentModeSetting(mode=mode, agent_id=payload.agent_id)
        session.add(setting)
    else:
        setting.agent_id = payload.agent_id
    await session.commit()
    await session.refresh(setting)
    return {
        "mode": mode,
        "label": MODE_LABELS[mode],
        "agent_id": setting.agent_id,
        "agent_name": profile.name,
    }


@router.post("/v1/agents/profiles", tags=["agents"], status_code=201)
async def create_agent_profile(
    payload: AgentProfileCreate,
    _identity: Annotated[str, Depends(require_authenticated_write)],
    session: Annotated[AsyncSession, Depends(get_db_session)],
):
    await ensure_agent_profiles(session)
    existing = await session.get(AgentProfile, payload.id)
    if existing is not None:
        raise HTTPException(status_code=409, detail="Agent profile ID already exists")
    profile = AgentProfile(
        id=payload.id,
        name=payload.name.strip(),
        description=payload.description.strip(),
        instructions=payload.instructions.strip(),
        model_role=payload.model_role,
        capabilities=payload.capabilities,
        enabled=True,
    )
    session.add(profile)
    await session.commit()
    await session.refresh(profile)
    return agent_profile_view(profile)


@router.put("/v1/agents/profiles/{profile_id}", tags=["agents"])
async def update_agent_profile(
    profile_id: str,
    payload: AgentProfileUpdate,
    _identity: Annotated[str, Depends(require_authenticated_write)],
    session: Annotated[AsyncSession, Depends(get_db_session)],
):
    await ensure_agent_profiles(session)
    profile = await session.get(AgentProfile, profile_id)
    if profile is None:
        raise HTTPException(status_code=404, detail="Agent profile not found")
    profile.name = payload.name.strip()
    profile.description = payload.description.strip()
    profile.instructions = payload.instructions.strip()
    profile.model_role = payload.model_role
    if payload.enabled is not None:
        if not payload.enabled:
            assigned = await session.scalar(
                select(AgentModeSetting).where(AgentModeSetting.agent_id == profile_id)
            )
            if assigned is not None:
                raise HTTPException(
                    status_code=409,
                    detail=f"Agent is assigned to the {assigned.mode} mode. Assign another agent first.",
                )
        profile.enabled = payload.enabled
    await session.commit()
    await session.refresh(profile)
    return agent_profile_view(profile)
