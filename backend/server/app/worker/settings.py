from __future__ import annotations

from typing import Any

from arq.connections import RedisSettings

from app.config.settings import get_settings
from app.core.container import AppContainer
from app.core.logging import configure_logging, logger
from app.db.session import wait_for_database
from app.worker.jobs import execute_run_job, resume_run_job


async def startup(ctx: dict[str, Any]) -> None:
    settings = get_settings()
    configure_logging(settings)
    container = AppContainer.build(settings)
    await wait_for_database(container.engine, settings)
    await container.coordinator.healthcheck()
    await container.object_store.healthcheck()
    await container.start()
    ctx["container"] = container
    logger.info("ARQ Worker启动完成")


async def shutdown(ctx: dict[str, Any]) -> None:
    container: AppContainer | None = ctx.get("container")
    if container is not None:
        await container.close()


class WorkerSettings:
    functions = [execute_run_job, resume_run_job]
    on_startup = startup
    on_shutdown = shutdown
    redis_settings = RedisSettings.from_dsn(get_settings().redis_url)
    max_jobs = 16
    job_timeout = 60 * 60
    keep_result = 60 * 60
    # Worker 被终止时，ARQ 会把 CancelledError 任务重新入队。最多允许两次恢复；
    # Attempt 的 invoking 哨兵保证恢复只会标记 uncertain，不会重复付费请求。
    max_tries = 3
