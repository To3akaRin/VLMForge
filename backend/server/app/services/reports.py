from __future__ import annotations

from typing import Literal, cast

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.container import AppContainer
from app.core.exceptions import BusinessException
from app.repositories.runs import RunRepository
from app.schemas.reports import ReportDetail, ReportExport


class ReportService:
    _CONTENT_TYPES = {
        "json": "application/json; charset=utf-8",
        "markdown": "text/markdown; charset=utf-8",
        "html": "text/html; charset=utf-8",
        "csv": "text/csv; charset=utf-8",
    }
    _EXTENSIONS = {"json": "json", "markdown": "md", "html": "html", "csv": "csv"}

    def __init__(self, container: AppContainer) -> None:
        self.container = container

    async def get_detail(self, session: AsyncSession, run_id: str) -> ReportDetail:
        row = await RunRepository(session).report(run_id)
        if row is None:
            raise BusinessException(40450, "报告尚未生成", http_status=404)
        return ReportDetail(
            id=row.id,
            run_id=row.run_id,
            report_digest=row.report_digest,
            decision=row.decision_json,
            formats=sorted(row.artifact_ids_json),
            created_at=row.created_at,
        )

    async def export(
        self, session: AsyncSession, run_id: str, format_name: str
    ) -> ReportExport:
        repository = RunRepository(session)
        row = await repository.report(run_id)
        if row is None:
            raise BusinessException(40450, "报告尚未生成", http_status=404)
        artifact_id = row.artifact_ids_json.get(format_name)
        if not artifact_id:
            raise BusinessException(40451, "所需报告格式不存在", http_status=404)
        artifact = await repository.artifact(str(artifact_id))
        if artifact is None:
            raise BusinessException(50051, "报告索引损坏", http_status=500)
        content = (await self.container.object_store.get_bytes(artifact.object_key)).decode("utf-8")
        return ReportExport(
            format=cast(Literal["json", "markdown", "html", "csv"], format_name),
            content_type=self._CONTENT_TYPES[format_name],
            filename=f"vlmforge-{run_id}.{self._EXTENSIONS[format_name]}",
            content=content,
        )
