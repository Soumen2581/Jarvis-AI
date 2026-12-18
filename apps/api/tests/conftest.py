"""Pytest fixtures for API tests."""

from __future__ import annotations

import os
from collections.abc import AsyncGenerator

import pytest_asyncio
from httpx import ASGITransport, AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

# Force test database — never reuse the development DATABASE_URL from .env
os.environ["DEVOS_ENV"] = "test"
os.environ["DATABASE_URL"] = os.environ.get(
    "TEST_DATABASE_URL",
    "postgresql+asyncpg://devos:devos@localhost:5432/devos_test",
)
os.environ["REDIS_URL"] = os.environ.get("TEST_REDIS_URL", "redis://localhost:6379/1")
os.environ["OPENAI_API_KEY"] = ""
os.environ["ANTHROPIC_API_KEY"] = ""
os.environ["JARVIS_AGENT_RUNTIME"] = "auto"
os.environ["HERMES_ENABLED"] = "false"
os.environ["HERMES_API_KEY"] = ""
os.environ["OPENJARVIS_ENABLED"] = "false"
os.environ["OPENJARVIS_API_KEY"] = ""
os.environ["OLLAMA_ENABLED"] = "false"
os.environ["OLLAMA_DEFAULT_MODEL"] = ""
os.environ["PROACTIVE_MONITOR_ENABLED"] = "false"
os.environ["VOICE_DAEMON_ENABLED"] = "false"
os.environ["WAKE_WORD_ENABLED"] = "false"
os.environ["DESKTOP_ACTIONS_ENABLED"] = "false"
os.environ["AUTONOMOUS_EXECUTION_ENABLED"] = "false"
os.environ["API_CORS_ORIGINS"] = "http://localhost:3100"
# Soft mode for suite-wide compatibility; M4 tests enable hard enforcement explicitly
os.environ.setdefault("AI_BUDGET_ENFORCEMENT", "false")

from app.core.config import get_settings

get_settings.cache_clear()

from app.db.base import Base
from app.db.redis import close_redis
from app.db.session import get_db
from app.main import app


@pytest_asyncio.fixture(autouse=True)
async def _reset_redis_client():
    from app.ai.registry import reset_model_registry
    from app.db.session import engine as global_engine

    reset_model_registry()
    await close_redis()
    yield
    await close_redis()
    await global_engine.dispose()
    reset_model_registry()



@pytest_asyncio.fixture
async def db_engine():
    settings = get_settings()
    assert "devos_test" in settings.database_url, "Refusing to run tests against non-test DB"
    engine = create_async_engine(settings.database_url, pool_pre_ping=True)
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.drop_all)
        await conn.run_sync(Base.metadata.create_all)
    yield engine
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.drop_all)
    await engine.dispose()


@pytest_asyncio.fixture
async def db_session(db_engine) -> AsyncGenerator[AsyncSession, None]:
    session_factory = async_sessionmaker(db_engine, class_=AsyncSession, expire_on_commit=False)
    async with session_factory() as session:
        yield session


@pytest_asyncio.fixture
async def client(db_engine) -> AsyncGenerator[AsyncClient, None]:
    session_factory = async_sessionmaker(db_engine, class_=AsyncSession, expire_on_commit=False)

    async def override_get_db() -> AsyncGenerator[AsyncSession, None]:
        async with session_factory() as session:
            try:
                yield session
                await session.commit()
            except Exception:
                await session.rollback()
                raise

    app.dependency_overrides[get_db] = override_get_db
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as ac:
        yield ac
    app.dependency_overrides.clear()
