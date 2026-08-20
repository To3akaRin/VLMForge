from __future__ import annotations

from fastapi import APIRouter

from app.core.dependencies import ContainerDep, SessionDep
from app.core.responses import ApiResponse, ok
from app.schemas.runs import RunDetail
from app.services.demo import DemoService

router = APIRouter(tags=["Demo"])


@router.post("/demo", response_model=ApiResponse[RunDetail], summary="启动无需密钥的 Replay Demo")
async def create_demo(session: SessionDep, container: ContainerDep) -> ApiResponse[RunDetail]:
    return ok(await DemoService(container).create(session), "Replay Demo 已启动")
