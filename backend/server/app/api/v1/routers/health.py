from __future__ import annotations

from fastapi import APIRouter, Response

from app.core.dependencies import ContainerDep
from app.core.responses import ApiResponse, ok
from app.schemas.health import Liveness, Readiness
from app.services.health import HealthService

router = APIRouter(prefix="/health", tags=["Health"])


@router.get("/live", response_model=ApiResponse[Liveness], summary="检查服务进程存活")
async def live() -> ApiResponse[Liveness]:
    return ok(Liveness())


@router.get("/ready", response_model=ApiResponse[Readiness], summary="检查全部必需依赖")
async def ready(container: ContainerDep, response: Response) -> ApiResponse[Readiness]:
    result = await HealthService(container).readiness()
    if result.status != "ready":
        response.status_code = 503
    return ok(result, msg="ready" if result.status == "ready" else "not ready")
