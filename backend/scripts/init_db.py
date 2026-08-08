import asyncio
from sqlalchemy import text
from sqlalchemy.ext.asyncio import create_async_engine
from app.core.config import settings
from app.models.db import Base


async def init():
    # asyncpg-based engine for enabling the extension + creating tables
    async_url = settings.database_url.replace(
        "postgresql+psycopg", "postgresql+asyncpg"
    )
    engine = create_async_engine(async_url, echo=True)

    async with engine.begin() as conn:
        await conn.execute(text("CREATE EXTENSION IF NOT EXISTS vector"))
        await conn.run_sync(Base.metadata.create_all)

    await engine.dispose()
    print("Database initialized.")


if __name__ == "__main__":
    asyncio.run(init())
