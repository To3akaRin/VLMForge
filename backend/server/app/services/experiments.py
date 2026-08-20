from __future__ import annotations

from sqlalchemy.ext.asyncio import AsyncSession
from vlmforge.domain.models import ExperimentSpec

from app.core.exceptions import BusinessException
from app.db.models import CandidateModel, ExperimentModel
from app.repositories.experiments import ExperimentRepository
from app.schemas.experiments import ExperimentDetail, ExperimentSummary


class ExperimentService:
    async def create(self, session: AsyncSession, spec: ExperimentSpec) -> ExperimentDetail:
        repository = ExperimentRepository(session)
        if not await repository.dataset_exists(spec.dataset_id):
            raise BusinessException(40410, "数据集不存在", http_status=404)
        candidate_ids = [candidate.id for candidate in spec.candidates]
        if len(candidate_ids) != len(set(candidate_ids)):
            raise BusinessException(42220, "候选 id 不允许重复", http_status=422)
        experiment = ExperimentModel(
            name=spec.name,
            dataset_id=spec.dataset_id,
            spec_json=spec.model_dump(mode="json"),
        )
        candidates = [
            CandidateModel(
                experiment_id="",
                candidate_key=candidate.id,
                name=candidate.name,
                adapter=candidate.adapter.value,
                model=candidate.model,
                spec_json=candidate.model_dump(mode="json"),
            )
            for candidate in spec.candidates
        ]
        await repository.add(experiment, candidates)
        await session.commit()
        return self._detail(experiment, spec)

    async def get(self, session: AsyncSession, experiment_id: str) -> ExperimentDetail:
        repository = ExperimentRepository(session)
        row = await repository.get(experiment_id)
        if row is None:
            raise BusinessException(40420, "实验不存在", http_status=404)
        return self._detail(row, ExperimentSpec.model_validate(row.spec_json))

    @staticmethod
    def _detail(row: ExperimentModel, spec: ExperimentSpec) -> ExperimentDetail:
        summary = ExperimentSummary(
            id=row.id,
            name=row.name,
            dataset_id=row.dataset_id,
            candidate_count=len(spec.candidates),
            human_review=spec.human_review,
            created_at=row.created_at,
        )
        return ExperimentDetail(**summary.model_dump(), spec=spec)
