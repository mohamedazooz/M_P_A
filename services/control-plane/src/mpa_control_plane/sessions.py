from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from .auth import require_authenticated_read, require_authenticated_write
from .database import get_db_session
from .models import ChatMessage, ChatSession
from .schemas import (
    ChatMessageCreate,
    ChatMessageView,
    ChatSessionCreate,
    ChatSessionUpdate,
    ChatSessionView,
)

router = APIRouter()


async def _get_session_or_404(session_id: UUID, session: AsyncSession) -> ChatSession:
    chat_session = await session.get(ChatSession, session_id)
    if chat_session is None:
        raise HTTPException(status_code=404, detail="Session not found")
    return chat_session


@router.post("/v1/sessions", response_model=ChatSessionView, status_code=status.HTTP_201_CREATED)
async def create_chat_session(
    payload: ChatSessionCreate,
    _identity: Annotated[str, Depends(require_authenticated_write)],
    session: Annotated[AsyncSession, Depends(get_db_session)],
) -> ChatSessionView:
    chat_session = ChatSession(title=payload.title, project_slug=payload.project_slug)
    session.add(chat_session)
    await session.commit()
    await session.refresh(chat_session)
    return ChatSessionView.model_validate(chat_session)


@router.get("/v1/sessions", response_model=list[ChatSessionView])
async def list_chat_sessions(
    _identity: Annotated[str, Depends(require_authenticated_read)],
    session: Annotated[AsyncSession, Depends(get_db_session)],
    limit: Annotated[int, Query(ge=1, le=100)] = 50,
    include_archived: bool = False,
) -> list[ChatSessionView]:
    query = select(ChatSession).order_by(ChatSession.updated_at.desc()).limit(limit)
    if not include_archived:
        query = query.where(ChatSession.archived.is_(False))
    rows = await session.scalars(query)
    return [ChatSessionView.model_validate(row) for row in rows]


@router.patch("/v1/sessions/{session_id}", response_model=ChatSessionView)
async def update_chat_session(
    session_id: UUID,
    payload: ChatSessionUpdate,
    _identity: Annotated[str, Depends(require_authenticated_write)],
    session: Annotated[AsyncSession, Depends(get_db_session)],
) -> ChatSessionView:
    chat_session = await _get_session_or_404(session_id, session)
    if payload.title is not None:
        chat_session.title = payload.title
    if payload.archived is not None:
        chat_session.archived = payload.archived
    await session.commit()
    await session.refresh(chat_session)
    return ChatSessionView.model_validate(chat_session)


@router.delete("/v1/sessions/{session_id}", status_code=status.HTTP_200_OK)
async def delete_chat_session(
    session_id: UUID,
    _identity: Annotated[str, Depends(require_authenticated_write)],
    session: Annotated[AsyncSession, Depends(get_db_session)],
) -> dict[str, str]:
    chat_session = await _get_session_or_404(session_id, session)
    await session.delete(chat_session)
    await session.commit()
    return {"status": "deleted"}


@router.get(
    "/v1/sessions/{session_id}/messages",
    response_model=list[ChatMessageView],
)
async def list_session_messages(
    session_id: UUID,
    _identity: Annotated[str, Depends(require_authenticated_read)],
    session: Annotated[AsyncSession, Depends(get_db_session)],
    limit: Annotated[int, Query(ge=1, le=500)] = 200,
) -> list[ChatMessageView]:
    await _get_session_or_404(session_id, session)
    rows = await session.scalars(
        select(ChatMessage)
        .where(ChatMessage.session_id == session_id)
        .order_by(ChatMessage.created_at.asc(), ChatMessage.id.asc())
        .limit(limit)
    )
    return [ChatMessageView.model_validate(row) for row in rows]


@router.post(
    "/v1/sessions/{session_id}/messages",
    response_model=ChatMessageView,
    status_code=status.HTTP_201_CREATED,
)
async def append_session_message(
    session_id: UUID,
    payload: ChatMessageCreate,
    _identity: Annotated[str, Depends(require_authenticated_write)],
    session: Annotated[AsyncSession, Depends(get_db_session)],
) -> ChatMessageView:
    chat_session = await _get_session_or_404(session_id, session)
    if payload.run_id:
        existing = await session.scalars(
            select(ChatMessage).where(
                ChatMessage.session_id == session_id,
                ChatMessage.role == payload.role,
                ChatMessage.run_id == payload.run_id,
            )
        )
        duplicate = existing.first()
        if duplicate is not None:
            return ChatMessageView.model_validate(duplicate)
    message = ChatMessage(
        session_id=chat_session.id,
        role=payload.role,
        content=payload.content,
        run_id=payload.run_id,
    )
    session.add(message)
    await session.commit()
    await session.refresh(message)
    return ChatMessageView.model_validate(message)


async def persist_run_user_message(
    db: AsyncSession,
    session_id: str | None,
    input_text: str,
    run_id: str,
) -> None:
    """Best-effort persistence of the user prompt when the run targets a backend session."""
    if not session_id or not input_text.strip():
        return
    try:
        key = UUID(session_id)
    except ValueError:
        return
    try:
        chat_session = await db.get(ChatSession, key)
        if chat_session is None:
            return
        existing = await db.scalars(
            select(ChatMessage).where(
                ChatMessage.session_id == key,
                ChatMessage.role == "user",
                ChatMessage.run_id == run_id,
            )
        )
        if existing.first() is not None:
            return
        db.add(ChatMessage(session_id=key, role="user", content=input_text, run_id=run_id))
        await db.commit()
    except Exception:
        return
