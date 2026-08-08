import os
import pytest
import pytest_asyncio
from sqlalchemy.ext.asyncio import create_async_engine, async_sessionmaker
from sqlalchemy import text

os.environ["USE_FAKE_LLM"] = "true"


def _build_test_db_url() -> str:
    from app.core.config import settings

    # swap the database name to _test, keep host/port/user/password exactly as configured
    async_url = settings.database_url.replace(
        "postgresql+psycopg", "postgresql+asyncpg"
    )
    base, _, dbname = async_url.rpartition("/")
    return f"{base}/{dbname}_test"


TEST_DATABASE_URL = _build_test_db_url()


@pytest_asyncio.fixture(scope="function")
async def db_session():
    from app.models.db import Base

    engine = create_async_engine(TEST_DATABASE_URL)
    async with engine.begin() as conn:
        await conn.execute(text("CREATE EXTENSION IF NOT EXISTS vector"))
        await conn.run_sync(Base.metadata.drop_all)
        await conn.run_sync(Base.metadata.create_all)

    SessionLocal = async_sessionmaker(engine, expire_on_commit=False)

    import app.core.db as db_module

    original = db_module.AsyncSessionLocal
    db_module.AsyncSessionLocal = SessionLocal

    async with SessionLocal() as session:
        yield session

    db_module.AsyncSessionLocal = original
    await engine.dispose()
