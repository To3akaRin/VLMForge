from __future__ import annotations

from fastapi import APIRouter

from app.core.responses import ApiResponse, ok
from app.schemas.candidates import CandidatePreflightRequest, CandidatePreflightResult
from app.services.candidates import CandidateService

router = APIRouter(prefix="/candidates", tags=["Candidates"])


@router.post(
    "/preflight",
    response_model=ApiResponse[CandidatePreflightResult],
    summary="静态预检候选配置与 Schema",
)
async def preflight_candidate(
    request: CandidatePreflightRequest,
) -> ApiResponse[CandidatePreflightResult]:
    return ok(CandidateService().preflight(request.candidate, request.json_schema))
