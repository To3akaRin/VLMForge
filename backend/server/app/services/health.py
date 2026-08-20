from __future__ import annotations

from sqlalchemy import text

from app.core.container import AppContainer
from app.core.logging import logger
from app.schemas.health import DependencyHealth, Readiness


class HealthService:
    def __init__(self, container: AppContainer) -> None:
        self.container = container

    async def readiness(self) -> Readiness:
        state = {"postgres": False, "redis": False, "minio": False}
        try:
            async with self.container.engine.connect() as connection:
                state["postgres"] = (await connection.execute(text("SELECT 1"))).scalar_one() == 1
        except Exception as exc:
            logger.warning("readiness失败 dependency=postgres error_type={}", type(exc).__name__)
        try:
            await self.container.coordinator.healthcheck()
            state["redis"] = True
        except Exception as exc:
            logger.warning("readiness失败 dependency=redis error_type={}", type(exc).__name__)
        try:
            await self.container.object_store.healthcheck()
            state["minio"] = True
        except Exception as exc:
            logger.warning("readiness失败 dependency=minio error_type={}", type(exc).__name__)
        dependencies = DependencyHealth(**state)
        return Readiness(
            status="ready" if all(state.values()) else "not_ready",
            dependencies=dependencies,
        )
