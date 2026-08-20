from __future__ import annotations

from datetime import UTC, datetime

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.container import AppContainer
from app.core.exceptions import BusinessException
from app.db.models import ReviewModel
from app.repositories.runs import RunRepository
from app.schemas.reviews import ReviewResumeRequest, ReviewResumeResult, ReviewTask


class ReviewService:
    def __init__(self, container: AppContainer) -> None:
        self.container = container

    async def get(self, session: AsyncSession, review_id: str) -> ReviewTask:
        row = await RunRepository(session).review(review_id)
        if row is None:
            raise BusinessException(40440, "评审任务不存在", http_status=404)
        return self._schema(row)

    async def submit(
        self,
        session: AsyncSession,
        review_id: str,
        request: ReviewResumeRequest,
    ) -> ReviewResumeResult:
        repository = RunRepository(session)
        row = await repository.review(review_id, for_update=True)
        if row is None:
            raise BusinessException(40440, "评审任务不存在", http_status=404)
        if row.status == "completed":
            saved_payload = row.response_json or {
                "review_id": row.id,
                "decisions": [
                    decision.model_dump(mode="json") for decision in request.decisions
                ],
            }
            try:
                await self.container.enqueue_resume(row.run_id, row.id, saved_payload)
            except Exception as exc:
                raise BusinessException(
                    50320, "评审已保存，但恢复任务暂时无法入队", http_status=503
                ) from exc
            return ReviewResumeResult(run_id=row.run_id, accepted=0, resumed=True)
        mapping = row.metadata_json.get("option_mapping", {})
        invalid_options = [
            decision.winner_option_id
            for decision in request.decisions
            if decision.winner_option_id not in mapping
            or mapping[decision.winner_option_id].get("case_id") != decision.case_id
        ]
        if invalid_options:
            raise BusinessException(
                42240,
                "评审选项不存在或不属于当前盲评任务",
                http_status=422,
            )
        decisions = [decision.model_dump(mode="json") for decision in request.decisions]
        payload = {"review_id": row.id, "decisions": decisions}
        row.response_json = payload
        row.status = "completed"
        row.completed_at = datetime.now(UTC)
        await session.commit()
        try:
            await self.container.enqueue_resume(row.run_id, row.id, payload)
        except Exception as exc:
            raise BusinessException(
                50320, "评审已保存，但恢复任务暂时无法入队", http_status=503
            ) from exc
        return ReviewResumeResult(
            run_id=row.run_id,
            accepted=len(decisions),
            resumed=True,
        )

    @staticmethod
    def _schema(row: ReviewModel) -> ReviewTask:
        return ReviewTask(
            id=row.id,
            review_key=row.review_key,
            status=row.status,
            prompt=row.prompt_json,
            response=row.response_json,
            created_at=row.created_at,
            completed_at=row.completed_at,
        )
