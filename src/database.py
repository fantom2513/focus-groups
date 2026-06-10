"""Async SQLAlchemy: два пула соединений для focus-groups.

- AsyncSessionLocal  — request pool (HTTP-запросы)
- BackgroundSessionLocal — background pool (LLM-задачи, bulkhead)
"""
from collections.abc import AsyncGenerator

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from .config import settings
from .models.base import Base  # noqa: F401


engine = create_async_engine(
    settings.database_url,
    pool_size=settings.db_pool_size,
    max_overflow=settings.db_max_overflow,
    pool_pre_ping=True,
    pool_timeout=settings.db_pool_timeout,
    pool_recycle=settings.db_pool_recycle,
)

AsyncSessionLocal = async_sessionmaker(
    bind=engine,
    class_=AsyncSession,
    expire_on_commit=False,
)

bg_engine = create_async_engine(
    settings.database_url,
    pool_size=settings.bg_db_pool_size,
    max_overflow=settings.bg_db_max_overflow,
    pool_pre_ping=True,
    pool_recycle=settings.db_pool_recycle,
)

BackgroundSessionLocal = async_sessionmaker(
    bind=bg_engine,
    class_=AsyncSession,
    expire_on_commit=False,
)


async def get_db() -> AsyncGenerator[AsyncSession, None]:
    async with AsyncSessionLocal() as session:
        try:
            yield session
            await session.commit()
        except Exception:
            await session.rollback()
            raise


async def dispose_engines() -> None:
    await engine.dispose()
    await bg_engine.dispose()
