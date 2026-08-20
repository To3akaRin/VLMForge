"""VLMForge FastAPI 应用入口。"""

from __future__ import annotations

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api.v1.router import api_router
from app.api.v1.routers.health import router as health_router
from app.config.settings import Settings, get_settings
from app.core.container import AppContainer
from app.core.exceptions import register_exception_handlers
from app.core.logging import configure_logging, logger
from app.core.middleware import RequestIDMiddleware
from app.db.session import wait_for_database


def create_app(
    settings: Settings | None = None,
    *,
    container: AppContainer | None = None,
    run_startup_checks: bool | None = None,
) -> FastAPI:
    resolved = settings or get_settings()
    owned_container = container is None
    dependencies = container or AppContainer.build(resolved)
    should_check = (
        resolved.startup_dependency_checks
        if run_startup_checks is None
        else run_startup_checks
    )

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        configure_logging(resolved)
        app.state.container = dependencies
        if should_check:
            await wait_for_database(dependencies.engine, resolved)
            await dependencies.coordinator.healthcheck()
            await dependencies.object_store.healthcheck()
        await dependencies.start()
        logger.info("VLMForge API启动完成 environment={}", resolved.environment)
        try:
            yield
        finally:
            if owned_container:
                await dependencies.close()

    app = FastAPI(
        title="VLMForge API",
        version="0.1.0",
        description="基于私有图片、JSON Schema 与业务约束的视觉模型选型服务。",
        lifespan=lifespan,
    )
    app.add_middleware(RequestIDMiddleware)
    app.add_middleware(
        CORSMiddleware,
        allow_origins=resolved.cors_origins,
        allow_credentials=False,
        allow_methods=["GET", "POST", "DELETE", "OPTIONS"],
        allow_headers=["Content-Type", "X-Request-ID", "Last-Event-ID"],
    )
    register_exception_handlers(app)
    app.include_router(health_router)
    app.include_router(api_router, prefix=resolved.api_prefix)
    return app


app = create_app()
