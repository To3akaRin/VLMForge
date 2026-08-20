from __future__ import annotations

import random
from datetime import UTC, datetime
from typing import Any, cast

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import (
    ArtifactModel,
    AttemptModel,
    CandidateModel,
    DatasetCaseModel,
    EvaluationModel,
    ExperimentModel,
    ReportModel,
    ReviewModel,
    RunEventModel,
    RunModel,
)


class RunRepository:
    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    async def add(self, run: RunModel) -> RunModel:
        self.session.add(run)
        await self.session.flush()
        return run

    async def find_idempotent(self, experiment_id: str, key: str) -> RunModel | None:
        return cast(
            RunModel | None,
            await self.session.scalar(
                select(RunModel).where(
                    RunModel.experiment_id == experiment_id,
                    RunModel.idempotency_key == key,
                )
            ),
        )

    async def get(self, run_id: str, *, for_update: bool = False) -> RunModel | None:
        statement = select(RunModel).where(RunModel.id == run_id)
        if for_update:
            statement = statement.with_for_update()
        return cast(RunModel | None, await self.session.scalar(statement))

    async def experiment(self, experiment_id: str) -> ExperimentModel | None:
        return await self.session.get(ExperimentModel, experiment_id)

    async def set_status(
        self,
        run: RunModel,
        status: str,
        *,
        error_summary: str | None = None,
    ) -> None:
        run.status = status
        run.error_summary = error_summary
        if status in {"preflight", "running"} and run.started_at is None:
            run.started_at = datetime.now(UTC)
        if status in {"completed", "partial", "failed", "cancelled"}:
            run.finished_at = datetime.now(UTC)
        await self.session.flush()

    async def add_event(
        self,
        run_id: str,
        *,
        event_type: str,
        status: str,
        node: str | None = None,
        candidate_id: str | None = None,
        case_id: str | None = None,
        progress_completed: int | None = None,
        progress_total: int | None = None,
        payload: dict[str, Any] | None = None,
    ) -> RunEventModel:
        run = await self.get(run_id, for_update=True)
        if run is None:
            raise LookupError(f"run 不存在: {run_id}")
        sequence = int(
            await self.session.scalar(
                select(func.coalesce(func.max(RunEventModel.sequence), 0)).where(
                    RunEventModel.run_id == run_id
                )
            )
            or 0
        ) + 1
        event = RunEventModel(
            run_id=run_id,
            sequence=sequence,
            event_type=event_type,
            status=status,
            node=node,
            candidate_id=candidate_id,
            case_id=case_id,
            progress_completed=progress_completed,
            progress_total=progress_total,
            payload_json=payload or {},
        )
        self.session.add(event)
        await self.session.flush()
        return event

    async def events_after(
        self, run_id: str, sequence: int, limit: int = 500
    ) -> list[RunEventModel]:
        return list(
            (
                await self.session.scalars(
                    select(RunEventModel)
                    .where(RunEventModel.run_id == run_id, RunEventModel.sequence > sequence)
                    .order_by(RunEventModel.sequence)
                    .limit(limit)
                )
            ).all()
        )

    async def existing_attempts(self, run_id: str) -> list[AttemptModel]:
        return list(
            (
                await self.session.scalars(
                    select(AttemptModel)
                    .where(AttemptModel.run_id == run_id)
                    .order_by(AttemptModel.plan_index, AttemptModel.id)
                )
            ).all()
        )

    async def plan_attempts(self, run: RunModel) -> list[AttemptModel]:
        existing = await self.existing_attempts(run.id)
        if existing:
            return existing
        experiment = await self.experiment(run.experiment_id)
        if experiment is None:
            raise LookupError("experiment 不存在")
        candidates = list(
            (
                await self.session.scalars(
                    select(CandidateModel)
                    .where(CandidateModel.experiment_id == experiment.id)
                    .order_by(CandidateModel.candidate_key)
                )
            ).all()
        )
        cases = list(
            (
                await self.session.scalars(
                    select(DatasetCaseModel)
                    .where(DatasetCaseModel.dataset_id == experiment.dataset_id)
                    .order_by(DatasetCaseModel.case_id)
                )
            ).all()
        )
        protocol = experiment.spec_json.get("protocol", {})
        repeats = int(protocol.get("repeats_per_case", 3))
        warmups = int(protocol.get("warmup_requests_per_candidate", 1))
        random_seed = int(protocol.get("random_seed", 42))
        planned: list[AttemptModel] = []
        for candidate in candidates:
            if cases:
                for warmup_index in range(warmups):
                    warmup_case = cases[warmup_index % len(cases)]
                    planned.append(
                        AttemptModel(
                            run_id=run.id,
                            dataset_case_id=warmup_case.id,
                            case_id=warmup_case.case_id,
                            candidate_id=candidate.id,
                            candidate_key=candidate.candidate_key,
                            repeat_index=warmup_index,
                            warmup=True,
                            status="planned",
                        )
                    )
            for case in cases:
                for repeat_index in range(repeats):
                    planned.append(
                        AttemptModel(
                            run_id=run.id,
                            dataset_case_id=case.id,
                            case_id=case.case_id,
                            candidate_id=candidate.id,
                            candidate_key=candidate.candidate_key,
                            repeat_index=repeat_index,
                            warmup=False,
                            status="planned",
                        )
                    )
        random.Random(random_seed).shuffle(planned)
        for plan_index, attempt in enumerate(planned):
            attempt.plan_index = plan_index
        self.session.add_all(planned)
        await self.session.flush()
        return planned

    async def get_attempt(
        self, attempt_id: str, *, for_update: bool = False
    ) -> AttemptModel | None:
        statement = select(AttemptModel).where(AttemptModel.id == attempt_id)
        if for_update:
            statement = statement.with_for_update()
        return cast(AttemptModel | None, await self.session.scalar(statement))

    async def candidate(self, candidate_id: str) -> CandidateModel | None:
        return await self.session.get(CandidateModel, candidate_id)

    async def dataset_case(self, case_id: str) -> DatasetCaseModel | None:
        return await self.session.get(DatasetCaseModel, case_id)

    async def add_artifact(self, artifact: ArtifactModel) -> ArtifactModel:
        self.session.add(artifact)
        await self.session.flush()
        return artifact

    async def artifact(self, artifact_id: str) -> ArtifactModel | None:
        return await self.session.get(ArtifactModel, artifact_id)

    async def upsert_evaluation(
        self,
        attempt_id: str,
        evaluator: str,
        *,
        score: float | None,
        passed: bool | None,
        severity: str | None,
        details: dict[str, Any],
    ) -> EvaluationModel:
        row = await self.session.scalar(
            select(EvaluationModel).where(
                EvaluationModel.attempt_id == attempt_id,
                EvaluationModel.evaluator == evaluator,
            )
        )
        if row is None:
            row = EvaluationModel(attempt_id=attempt_id, evaluator=evaluator)
            self.session.add(row)
        row.score = score
        row.passed = passed
        row.severity = severity
        row.details_json = details
        await self.session.flush()
        return row

    async def evaluations_for_run(self, run_id: str) -> list[tuple[EvaluationModel, AttemptModel]]:
        result = await self.session.execute(
            select(EvaluationModel, AttemptModel)
            .join(AttemptModel, AttemptModel.id == EvaluationModel.attempt_id)
            .where(AttemptModel.run_id == run_id)
        )
        return list(result.tuples().all())

    async def ensure_review(
        self,
        run_id: str,
        review_key: str,
        prompt: dict[str, Any],
        metadata: dict[str, Any] | None = None,
    ) -> ReviewModel:
        row = await self.session.scalar(
            select(ReviewModel).where(
                ReviewModel.run_id == run_id, ReviewModel.review_key == review_key
            )
        )
        if row is None:
            row = ReviewModel(
                run_id=run_id,
                review_key=review_key,
                prompt_json=prompt,
                metadata_json=metadata or {},
            )
            self.session.add(row)
            await self.session.flush()
        return row

    async def reviews(self, run_id: str) -> list[ReviewModel]:
        return list(
            (
                await self.session.scalars(
                    select(ReviewModel)
                    .where(ReviewModel.run_id == run_id)
                    .order_by(ReviewModel.review_key)
                )
            ).all()
        )

    async def review(self, review_id: str, *, for_update: bool = False) -> ReviewModel | None:
        statement = select(ReviewModel).where(ReviewModel.id == review_id)
        if for_update:
            statement = statement.with_for_update()
        return cast(ReviewModel | None, await self.session.scalar(statement))

    async def save_review_responses(
        self, run_id: str, decisions: list[dict[str, Any]]
    ) -> int:
        rows = {row.review_key: row for row in await self.reviews(run_id)}
        accepted = 0
        for decision in decisions:
            review_key = str(decision.get("review_key", ""))
            row = rows.get(review_key)
            if row is None or row.status == "completed":
                continue
            row.response_json = decision
            row.status = "completed"
            row.completed_at = datetime.now(UTC)
            accepted += 1
        await self.session.flush()
        return accepted

    async def report(self, run_id: str) -> ReportModel | None:
        return cast(
            ReportModel | None,
            await self.session.scalar(
                select(ReportModel).where(ReportModel.run_id == run_id)
            ),
        )

    async def upsert_report(
        self,
        run_id: str,
        digest: str,
        decision: dict[str, Any],
        artifacts: dict[str, Any],
    ) -> ReportModel:
        row = await self.report(run_id)
        if row is None:
            row = ReportModel(run_id=run_id, report_digest=digest, decision_json=decision)
            self.session.add(row)
        row.report_digest = digest
        row.decision_json = decision
        row.artifact_ids_json = artifacts
        await self.session.flush()
        return row
