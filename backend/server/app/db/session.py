"""SQLAlchemy async engine、会话和有限启动门禁。"""

from __future__ import annotations

import asyncio
from collections.abc import AsyncIterator

from sqlalchemy import text
from sqlalchemy.ext.asyncio import (
    AsyncEngine,
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)

from app.config.settings import Settings
from app.core.logging import logger


def create_engine(settings: Settings) -> AsyncEngine:
    return create_async_engine(
        settings.database_url,
        pool_pre_ping=True,
        pool_recycle=1800,
        connect_args={"timeout": settings.database_connect_timeout_seconds},
    )


def create_session_factory(engine: AsyncEngine) -> async_sessionmaker[AsyncSession]:
    return async_sessionmaker(engine, expire_on_commit=False, autoflush=False)


async def wait_for_database(engine: AsyncEngine, settings: Settings) -> None:
    """使用业务 asyncpg 驱动有限重试，并实际执行 SELECT 1。"""

    last_error: Exception | None = None
    for attempt in range(1, settings.database_connect_retries + 1):
        try:
            async with asyncio.timeout(settings.database_connect_timeout_seconds):
                async with engine.connect() as connection:
                    value = (await connection.execute(text("SELECT 1"))).scalar_one()
                    if value != 1:
                        raise RuntimeError("SELECT 1 未返回 1")
            logger.info("PostgreSQL启动门禁通过 attempt={}", attempt)
            return
        except Exception as exc:  # 启动门禁必须覆盖驱动异常
            last_error = exc
            logger.warning(
                "PostgreSQL启动门禁失败 attempt={}/{} error_type={}",
                attempt,
                settings.database_connect_retries,
                type(exc).__name__,
            )
            if attempt < settings.database_connect_retries:
                await asyncio.sleep(settings.database_retry_delay_seconds)
    raise RuntimeError("PostgreSQL 连通性检查失败，服务拒绝启动") from last_error


async def session_scope(
    factory: async_sessionmaker[AsyncSession],
) -> AsyncIterator[AsyncSession]:
    async with factory() as session:
        try:
            yield session
        except Exception:
            await session.rollback()
            raise
