from __future__ import annotations

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import CandidateModel, DatasetModel, ExperimentModel


class ExperimentRepository:
    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    async def dataset_exists(self, dataset_id: str) -> bool:
        return bool(
            await self.session.scalar(
                select(func.count()).select_from(DatasetModel).where(DatasetModel.id == dataset_id)
            )
        )

    async def add(
        self,
        experiment: ExperimentModel,
        candidates: list[CandidateModel],
    ) -> ExperimentModel:
        self.session.add(experiment)
        await self.session.flush()
        for candidate in candidates:
            candidate.experiment_id = experiment.id
        self.session.add_all(candidates)
        await self.session.flush()
        return experiment

    async def get(self, experiment_id: str) -> ExperimentModel | None:
        return await self.session.get(ExperimentModel, experiment_id)

    async def candidates(self, experiment_id: str) -> list[CandidateModel]:
        return list(
            (
                await self.session.scalars(
                    select(CandidateModel)
                    .where(CandidateModel.experiment_id == experiment_id)
                    .order_by(CandidateModel.candidate_key)
                )
            ).all()
        )
