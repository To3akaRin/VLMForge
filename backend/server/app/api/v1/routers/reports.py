from __future__ import annotations

from typing import Annotated, Literal

from fastapi import APIRouter, Query

from app.core.dependencies import ContainerDep, SessionDep
from app.core.responses import ApiResponse, ok
from app.schemas.reports import ReportDetail, ReportExport
from app.services.reports import ReportService

router = APIRouter(prefix="/reports", tags=["Reports"])


@router.get(
    "/{run_id}",
    response_model=ApiResponse[ReportDetail | ReportExport],
    summary="查询或导出决策报告",
)
async def get_report(
    run_id: str,
    session: SessionDep,
    container: ContainerDep,
    format_name: Annotated[
        Literal["detail", "json", "markdown", "html", "csv"], Query(alias="format")
    ] = "detail",
) -> ApiResponse[ReportDetail | ReportExport]:
    service = ReportService(container)
    if format_name == "detail":
        return ok(await service.get_detail(session, run_id))
    return ok(await service.export(session, run_id, format_name))
