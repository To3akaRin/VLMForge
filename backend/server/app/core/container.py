"""应用依赖容器。"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from arq import create_pool
from arq.connections import ArqRedis, RedisSettings
from redis.asyncio import Redis
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession, async_sessionmaker

from app.config.settings import Settings
from app.core.object_store import ObjectStore
from app.core.redis_client import RedisCoordinator
from app.db.session import create_engine, create_session_factory


@dataclass(slots=True)
class AppContainer:
    settings: Settings
    engine: AsyncEngine
    session_factory: async_sessionmaker[AsyncSession]
    redis: Redis
    coordinator: RedisCoordinator
    object_store: ObjectStore
    arq: ArqRedis | None = None

    @classmethod
    def build(cls, settings: Settings) -> AppContainer:
        engine = create_engine(settings)
        session_factory = create_session_factory(engine)
        redis = Redis.from_url(settings.redis_url)
        return cls(
            settings=settings,
            engine=engine,
            session_factory=session_factory,
            redis=redis,
            coordinator=RedisCoordinator(redis),
            object_store=ObjectStore(settings),
        )

    async def start(self) -> None:
        self.arq = await create_pool(RedisSettings.from_dsn(self.settings.redis_url))

    async def close(self) -> None:
        if self.arq is not None:
            await self.arq.aclose()
        await self.redis.aclose()
        await self.engine.dispose()

    async def enqueue_run(self, run_id: str) -> Any:
        if self.arq is None:
            raise RuntimeError("ARQ 连接尚未初始化")
        return await self.arq.enqueue_job("execute_run_job", run_id, _job_id=f"run:{run_id}")

    async def enqueue_resume(
        self, run_id: str, review_id: str, payload: dict[str, Any]
    ) -> Any:
        if self.arq is None:
            raise RuntimeError("ARQ 连接尚未初始化")
        return await self.arq.enqueue_job(
            "resume_run_job",
            run_id,
            payload,
            _job_id=f"review:{review_id}",
        )
