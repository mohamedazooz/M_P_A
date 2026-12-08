import asyncio

from sqlalchemy import text

from .database import engine
from .models import Base


async def init() -> None:
    async with engine.begin() as connection:
        await connection.run_sync(Base.metadata.create_all)
        if engine.dialect.name == "postgresql":
            await connection.execute(
                text(
                    "ALTER TABLE chat_sessions "
                    "ADD COLUMN IF NOT EXISTS project_slug VARCHAR(80) NOT NULL DEFAULT ''"
                )
            )


if __name__ == "__main__":
    asyncio.run(init())
