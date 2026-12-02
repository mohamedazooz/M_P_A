from collections.abc import AsyncIterator
from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from .config import get_settings

settings = get_settings()
_database_url = settings.database_url.get_secret_value()

# SQLite (used by the unit tests) does not support the QueuePool options, so
# only apply the explicit pool budget for real server databases.
_engine_options: dict[str, Any] = {"pool_pre_ping": True}
if not _database_url.startswith("sqlite"):
    _engine_options.update(
        pool_size=settings.database_pool_size,
        max_overflow=settings.database_max_overflow,
        pool_timeout=settings.database_pool_timeout_seconds,
        pool_recycle=settings.database_pool_recycle_seconds,
    )

engine = create_async_engine(_database_url, **_engine_options)
SessionLocal = async_sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)


async def get_db_session() -> AsyncIterator[AsyncSession]:
    async with SessionLocal() as session:
        yield session


async def dispose_database() -> None:
    await engine.dispose()
