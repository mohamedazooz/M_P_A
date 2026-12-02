from __future__ import annotations

from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from .models import ModelRoleSetting

ROLE_LABELS = {
    "chat": "Chat Supervisor",
    "inspection": "Research & Inspection",
    "planning": "Plan & Execute Supervisor",
    "coding": "OpenHands Coding",
    "review": "Independent Review & QA",
}

# Deliberately blank. The owner must choose provider and model for every role.
DEFAULT_MODEL_ROLES = {
    role: ("", "", "medium") for role in ROLE_LABELS
}

# Clean only the previous assistant-inserted defaults when the owner has never
# explicitly saved a choice. configured=True permanently preserves the user's
# chosen model, even if its ID happens to match one of these historical values.
LEGACY_SEED_MODELS = {
    "openrouter/free",
    "z-ai/glm-5.3-flash",
    "deepseek/deepseek-v4.1-flash-1017",
    "deepseek/deepseek-v4.1-flash",
    "qwen/qwen3-coder-flash",
    "openai/gpt-oss-120b",
}


def model_role_view(row: ModelRoleSetting) -> dict[str, Any]:
    return {
        "role": row.role,
        "label": ROLE_LABELS[row.role],
        "provider": row.provider or "",
        "model": row.model or "",
        "reasoning_effort": row.reasoning_effort or "medium",
        "configured": bool(row.configured and row.provider and row.model),
        "updated_at": row.updated_at.isoformat() if row.updated_at else None,
    }


async def ensure_model_roles(session: AsyncSession) -> list[ModelRoleSetting]:
    rows: list[ModelRoleSetting] = []
    changed = False
    for role, (provider, model, reasoning_effort) in DEFAULT_MODEL_ROLES.items():
        row = await session.get(ModelRoleSetting, role)
        if row is None:
            row = ModelRoleSetting(
                role=role,
                provider=provider,
                model=model,
                reasoning_effort=reasoning_effort,
                configured=False,
            )
            session.add(row)
            changed = True
        elif not row.configured and row.model in LEGACY_SEED_MODELS:
            row.provider = ""
            row.model = ""
            row.configured = False
            changed = True
        rows.append(row)
    if changed:
        await session.commit()
    for row in rows:
        await session.refresh(row)
    return rows


async def get_model_role(session: AsyncSession, role: str) -> ModelRoleSetting:
    if role not in ROLE_LABELS:
        raise ValueError("Unknown model role")
    row = await session.get(ModelRoleSetting, role)
    if row is None:
        await ensure_model_roles(session)
        row = await session.get(ModelRoleSetting, role)
    if row is None:
        raise RuntimeError("Model role settings could not be initialized")
    return row


async def list_model_roles(session: AsyncSession) -> list[ModelRoleSetting]:
    await ensure_model_roles(session)
    result = await session.scalars(select(ModelRoleSetting))
    rows = list(result.all())
    order = {role: index for index, role in enumerate(ROLE_LABELS)}
    rows.sort(key=lambda row: order[row.role])
    return rows
