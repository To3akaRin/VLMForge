from __future__ import annotations

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.pool import StaticPool

from app.db.models import Base, DatasetModel, ExperimentModel, RunModel
from app.repositories.runs import RunRepository


async def _factory() -> tuple[object, async_sessionmaker[AsyncSession]]:
    engine = create_async_engine(
        "sqlite+aiosqlite://",
        poolclass=StaticPool,
        connect_args={"check_same_thread": False},
    )
    async with engine.begin() as connection:
        await connection.run_sync(Base.metadata.create_all)
    return engine, async_sessionmaker(engine, expire_on_commit=False)


async def test_event_sequence_is_monotonic_and_replayable() -> None:
    engine, factory = await _factory()
    async with factory() as session:
        dataset = DatasetModel(
            name="demo",
            version="1",
            digest="a" * 64,
            manifest_json={},
            prompt_text="prompt",
            schema_json={},
            rules_json=[],
            object_prefix="datasets/demo",
            case_count=0,
        )
        session.add(dataset)
        await session.flush()
        experiment = ExperimentModel(
            name="experiment",
            dataset_id=dataset.id,
            spec_json={},
        )
        session.add(experiment)
        await session.flush()
        run = RunModel(experiment_id=experiment.id, status="queued")
        repository = RunRepository(session)
        await repository.add(run)
        first = await repository.add_event(
            run.id, event_type="run.queued", status="queued"
        )
        second = await repository.add_event(
            run.id, event_type="run.running", status="running"
        )
        await session.commit()

    async with factory() as session:
        replay = await RunRepository(session).events_after(run.id, first.sequence)
    assert (first.sequence, second.sequence) == (1, 2)
    assert [item.sequence for item in replay] == [2]
    await engine.dispose()  # type: ignore[attr-defined]
