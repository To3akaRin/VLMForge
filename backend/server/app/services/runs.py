from __future__ import annotations

from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession
from vlmforge.domain.models import RunEvent, RunStatus

from app.core.container import AppContainer
from app.core.exceptions import BusinessException
from app.core.logging import logger
from app.db.models import DatasetModel, RunEventModel, RunModel
from app.repositories.experiments import ExperimentRepository
from app.repositories.runs import RunRepository
from app.schemas.runs import RunCancelResult, RunDetail, RunSummary

TERMINAL_RUN_STATUSES = {
    RunStatus.COMPLETED.value,
    RunStatus.PARTIAL.value,
    RunStatus.FAILED.value,
    RunStatus.CANCELLED.value,
}


class RunService:
    def __init__(self, container: AppContainer) -> None:
        self.container = container

    async def create(
        self,
        session: AsyncSession,
        experiment_id: str,
        idempotency_key: str | None,
    ) -> RunDetail:
        runs = RunRepository(session)
        if idempotency_key:
            existing = await runs.find_idempotent(experiment_id, idempotency_key)
            if existing is not None:
                return self._detail(existing)
        experiments = ExperimentRepository(session)
        experiment = await experiments.get(experiment_id)
        if experiment is None:
            raise BusinessException(40420, "实验不存在", http_status=404)
        dataset = await session.get(DatasetModel, experiment.dataset_id)
        if dataset is None:
            raise BusinessException(40920, "实验引用的数据集已不存在", http_status=409)
        candidates = await experiments.candidates(experiment.id)
        snapshot: dict[str, Any] = {
            "experiment": experiment.spec_json,
            "dataset": {
                "id": dataset.id,
                "digest": dataset.digest,
                "manifest": dataset.manifest_json,
                "prompt": dataset.prompt_text,
                "schema": dataset.schema_json,
                "rules": dataset.rules_json,
            },
            "candidates": [candidate.spec_json for candidate in candidates],
        }
        run = RunModel(
            experiment_id=experiment.id,
            idempotency_key=idempotency_key,
            status=RunStatus.QUEUED.value,
            snapshot_json=snapshot,
            summary_json={"progress_completed": 0, "progress_total": 0},
        )
        await runs.add(run)
        event = await runs.add_event(
            run.id,
            event_type="run.queued",
            status=RunStatus.QUEUED.value,
            node="api",
        )
        await session.commit()
        await self.container.coordinator.publish_event(run.id, event.sequence)
        try:
            await self.container.enqueue_run(run.id)
        except Exception as exc:
            logger.exception("运行入队失败 run_id={} error_type={}", run.id, type(exc).__name__)
            async with self.container.session_factory() as failure_session:
                failure_repo = RunRepository(failure_session)
                locked = await failure_repo.get(run.id, for_update=True)
                if locked is not None:
                    await failure_repo.set_status(
                        locked, RunStatus.FAILED.value, error_summary="后台任务入队失败"
                    )
                    failed_event = await failure_repo.add_event(
                        run.id,
                        event_type="run.failed",
                        status=RunStatus.FAILED.value,
                        node="api",
                        payload={"error_type": "queue_unavailable"},
                    )
                    await failure_session.commit()
                    await self.container.coordinator.publish_event(run.id, failed_event.sequence)
            raise BusinessException(50320, "后台任务队列暂不可用", http_status=503) from exc
        return self._detail(run)

    async def get(self, session: AsyncSession, run_id: str) -> RunDetail:
        row = await RunRepository(session).get(run_id)
        if row is None:
            raise BusinessException(40430, "运行不存在", http_status=404)
        return self._detail(row)

    async def cancel(self, session: AsyncSession, run_id: str) -> RunCancelResult:
        repository = RunRepository(session)
        row = await repository.get(run_id, for_update=True)
        if row is None:
            raise BusinessException(40430, "运行不存在", http_status=404)
        if row.status in TERMINAL_RUN_STATUSES:
            return RunCancelResult(
                run_id=row.id,
                status=RunStatus(row.status),
                cancel_requested=row.cancelled,
            )
        paused_for_review = row.status == RunStatus.WAITING_REVIEW.value
        row.cancelled = True
        if paused_for_review:
            await repository.set_status(row, RunStatus.CANCELLED.value)
            row.summary_json = {
                **row.summary_json,
                "review_status": "cancelled",
            }
        event = await repository.add_event(
            row.id,
            event_type="run.cancelled" if paused_for_review else "run.cancel_requested",
            status=row.status,
            node="api",
            progress_completed=int(row.summary_json.get("progress_completed", 0)),
            progress_total=int(row.summary_json.get("progress_total", 0)),
        )
        await session.commit()
        await self.container.coordinator.request_cancel(row.id)
        await self.container.coordinator.publish_event(row.id, event.sequence)
        return RunCancelResult(
            run_id=row.id,
            status=RunStatus(row.status),
            cancel_requested=True,
        )

    async def events_after(
        self, session: AsyncSession, run_id: str, sequence: int
    ) -> list[RunEvent]:
        repository = RunRepository(session)
        if await repository.get(run_id) is None:
            raise BusinessException(40430, "运行不存在", http_status=404)
        return [self._event(item) for item in await repository.events_after(run_id, sequence)]

    async def attempt_image(
        self,
        session: AsyncSession,
        run_id: str,
        attempt_id: str,
        image_index: int,
    ) -> tuple[bytes, str]:
        """只按当前运行中的 Attempt 解析图片对象，避免跨运行枚举对象键。"""

        repository = RunRepository(session)
        run = await repository.get(run_id)
        if run is None:
            raise BusinessException(40430, "运行不存在", http_status=404)
        attempt = await repository.get_attempt(attempt_id)
        if attempt is None or attempt.run_id != run_id:
            raise BusinessException(40460, "Attempt 不存在", http_status=404)
        dataset_case = await repository.dataset_case(attempt.dataset_case_id)
        snapshot_dataset = run.snapshot_json.get("dataset", {})
        snapshot_dataset_id = (
            snapshot_dataset.get("id") if isinstance(snapshot_dataset, dict) else None
        )
        if dataset_case is None or dataset_case.dataset_id != snapshot_dataset_id:
            raise BusinessException(40460, "Attempt 不存在", http_status=404)
        images = dataset_case.images_json
        if not isinstance(images, list):
            raise BusinessException(40960, "图片元数据无效", http_status=409)
        if image_index < 0 or image_index >= len(images):
            raise BusinessException(40461, "图片不存在", http_status=404)
        image = images[image_index]
        if not isinstance(image, dict):
            raise BusinessException(40960, "图片元数据无效", http_status=409)
        object_key = image.get("object_key")
        media_type = image.get("media_type")
        dataset = await session.get(DatasetModel, dataset_case.dataset_id)
        expected_prefix = f"{dataset.object_prefix.rstrip('/')}/" if dataset else ""
        if (
            dataset is None
            or not isinstance(object_key, str)
            or not object_key.startswith(expected_prefix)
            or media_type not in {"image/png", "image/jpeg", "image/webp"}
        ):
            raise BusinessException(40960, "图片元数据无效", http_status=409)
        try:
            content = await self.container.object_store.get_bytes(object_key)
        except Exception as exc:
            logger.exception(
                "读取Attempt图片失败 run_id={} attempt_id={} image_index={} error_type={}",
                run_id,
                attempt_id,
                image_index,
                type(exc).__name__,
            )
            raise BusinessException(50360, "图片对象暂不可用", http_status=503) from exc
        return content, str(media_type)

    @staticmethod
    def _summary(row: RunModel) -> RunSummary:
        return RunSummary(
            id=row.id,
            experiment_id=row.experiment_id,
            status=RunStatus(row.status),
            cancelled=row.cancelled,
            progress_completed=int(row.summary_json.get("progress_completed", 0)),
            progress_total=int(row.summary_json.get("progress_total", 0)),
            error_summary=row.error_summary,
            created_at=row.created_at,
            started_at=row.started_at,
            finished_at=row.finished_at,
        )

    @classmethod
    def _detail(cls, row: RunModel) -> RunDetail:
        return RunDetail(
            **cls._summary(row).model_dump(),
            snapshot=row.snapshot_json,
            summary=row.summary_json,
        )

    @staticmethod
    def _event(row: RunEventModel) -> RunEvent:
        return RunEvent(
            event_id=row.id,
            run_id=row.run_id,
            sequence=row.sequence,
            event_type=row.event_type,
            status=RunStatus(row.status),
            node=row.node,
            candidate_id=row.candidate_id,
            case_id=row.case_id,
            progress_completed=row.progress_completed,
            progress_total=row.progress_total,
            timestamp=row.created_at,
            payload=row.payload_json,
        )
