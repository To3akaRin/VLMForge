from __future__ import annotations

from fastapi import APIRouter

from app.core.dependencies import ContainerDep, SessionDep
from app.core.responses import ApiResponse, ok
from app.schemas.reviews import ReviewResumeRequest, ReviewResumeResult, ReviewTask
from app.services.reviews import ReviewService

router = APIRouter(prefix="/reviews", tags=["Reviews"])


@router.get("/{review_id}", response_model=ApiResponse[ReviewTask], summary="查询匿名评审任务")
async def get_review(
    review_id: str, session: SessionDep, container: ContainerDep
) -> ApiResponse[ReviewTask]:
    return ok(await ReviewService(container).get(session, review_id))


@router.post(
    "/{review_id}/submit",
    response_model=ApiResponse[ReviewResumeResult],
    summary="提交盲评并恢复 LangGraph",
)
async def submit_review(
    review_id: str,
    request: ReviewResumeRequest,
    session: SessionDep,
    container: ContainerDep,
) -> ApiResponse[ReviewResumeResult]:
    return ok(await ReviewService(container).submit(session, review_id, request), "评审已提交")
