from __future__ import annotations

from fastapi import APIRouter

from app.core.dependencies import SessionDep
from app.core.responses import ApiResponse, ok
from app.schemas.experiments import ExperimentCreate, ExperimentDetail
from app.services.experiments import ExperimentService

router = APIRouter(prefix="/experiments", tags=["Experiments"])


@router.post("", response_model=ApiResponse[ExperimentDetail], summary="创建不可变实验配置")
async def create_experiment(
    request: ExperimentCreate, session: SessionDep
) -> ApiResponse[ExperimentDetail]:
    return ok(await ExperimentService().create(session, request.spec), "实验创建完成")


@router.get(
    "/{experiment_id}",
    response_model=ApiResponse[ExperimentDetail],
    summary="查询实验详情",
)
async def get_experiment(experiment_id: str, session: SessionDep) -> ApiResponse[ExperimentDetail]:
    return ok(await ExperimentService().get(session, experiment_id))
