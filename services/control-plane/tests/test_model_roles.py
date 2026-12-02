from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine
from sqlalchemy.pool import StaticPool
import pytest

from mpa_control_plane.model_roles import DEFAULT_MODEL_ROLES, get_model_role, list_model_roles
from mpa_control_plane.models import Base


@pytest.mark.asyncio
async def test_model_roles_are_created_with_distinct_defaults_and_persist_updates() -> None:
    engine = create_async_engine(
        "sqlite+aiosqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    async with engine.begin() as connection:
        await connection.run_sync(Base.metadata.create_all)
    session_factory = async_sessionmaker(engine, expire_on_commit=False)
    try:
        async with session_factory() as session:
            roles = await list_model_roles(session)
            assert [row.role for row in roles] == list(DEFAULT_MODEL_ROLES)
            assert len({row.role for row in roles}) == 5
            assert all(not row.provider and not row.model for row in roles)
            chat = await get_model_role(session, "chat")
            assert chat.model == ""
            assert chat.provider == ""
            coding = await get_model_role(session, "coding")
            coding.provider = "gemini"
            coding.model = "gemini-2.5-flash"
            coding.reasoning_effort = "medium"
            coding.configured = True
            await session.commit()

        async with session_factory() as session:
            coding = await get_model_role(session, "coding")
            assert coding.model == "gemini-2.5-flash"
            assert coding.provider == "gemini"
            assert coding.configured is True
            assert coding.reasoning_effort == "medium"
    finally:
        await engine.dispose()


@pytest.mark.asyncio
async def test_unknown_model_role_is_rejected() -> None:
    engine = create_async_engine(
        "sqlite+aiosqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    async with engine.begin() as connection:
        await connection.run_sync(Base.metadata.create_all)
    session_factory = async_sessionmaker(engine, expire_on_commit=False)
    try:
        async with session_factory() as session:
            with pytest.raises(ValueError, match="Unknown model role"):
                await get_model_role(session, "made-up")
    finally:
        await engine.dispose()
