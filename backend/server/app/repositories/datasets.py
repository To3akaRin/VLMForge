from __future__ import annotations

from typing import Any, cast

from sqlalchemy import delete, func, select
from sqlalchemy.engine import CursorResult
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import DatasetCaseModel, DatasetModel


class DatasetRepository:
    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    async def find_duplicate(self, name: str, version: str, digest: str) -> DatasetModel | None:
        return cast(
            DatasetModel | None,
            await self.session.scalar(
                select(DatasetModel).where(
                    DatasetModel.name == name,
                    DatasetModel.version == version,
                    DatasetModel.digest == digest,
                )
            ),
        )

    async def add(self, dataset: DatasetModel, cases: list[DatasetCaseModel]) -> DatasetModel:
        self.session.add(dataset)
        await self.session.flush()
        for case in cases:
            case.dataset_id = dataset.id
        self.session.add_all(cases)
        await self.session.flush()
        return dataset

    async def list_page(
        self, page_no: int, page_size: int
    ) -> tuple[list[DatasetModel], int]:
        total = int(await self.session.scalar(select(func.count()).select_from(DatasetModel)) or 0)
        rows = list(
            (
                await self.session.scalars(
                    select(DatasetModel)
                    .order_by(DatasetModel.created_at.desc(), DatasetModel.id)
                    .offset((page_no - 1) * page_size)
                    .limit(page_size)
                )
            ).all()
        )
        return rows, total

    async def get(self, dataset_id: str) -> DatasetModel | None:
        return await self.session.get(DatasetModel, dataset_id)

    async def cases(self, dataset_id: str) -> list[DatasetCaseModel]:
        return list(
            (
                await self.session.scalars(
                    select(DatasetCaseModel)
                    .where(DatasetCaseModel.dataset_id == dataset_id)
                    .order_by(DatasetCaseModel.case_id)
                )
            ).all()
        )

    async def delete(self, dataset_id: str) -> bool:
        result = cast(
            CursorResult[Any],
            await self.session.execute(
                delete(DatasetModel).where(DatasetModel.id == dataset_id)
            ),
        )
        return bool(result.rowcount)
