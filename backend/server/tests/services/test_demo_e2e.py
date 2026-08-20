from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import httpx
import pytest
from langgraph.checkpoint.memory import InMemorySaver
from sqlalchemy import event, select
from sqlalchemy.ext.asyncio import (
    AsyncEngine,
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)

from app.config.settings import Settings
from app.db.models import (
    ArtifactModel,
    AttemptModel,
    Base,
    ReportModel,
    ReviewModel,
    RunEventModel,
    RunModel,
)
from app.graph.builder import build_run_graph
from app.main import create_app
from app.services.demo import DemoService
from app.services.runs import RunService
from app.services.workflow import WorkflowService


@dataclass(frozen=True)
class MemoryObject:
    object_key: str
    content_type: str
    sha256: str
    size_bytes: int


class MemoryObjectStore:
    def __init__(self) -> None:
        self.values: dict[str, bytes] = {}

    async def put_bytes(self, key: str, content: bytes, content_type: str) -> MemoryObject:
        self.values[key] = content
        return MemoryObject(key, content_type, hashlib.sha256(content).hexdigest(), len(content))

    async def get_bytes(self, key: str) -> bytes:
        return self.values[key]


class MemoryCoordinator:
    def __init__(self) -> None:
        self.events: list[tuple[str, int]] = []
        self.cancelled: set[str] = set()

    async def publish_event(self, run_id: str, sequence: int) -> None:
        self.events.append((run_id, sequence))

    async def is_cancelled(self, run_id: str) -> bool:
        return run_id in self.cancelled

    async def request_cancel(self, run_id: str) -> None:
        self.cancelled.add(run_id)


class FakeContainer:
    def __init__(self, factory: async_sessionmaker[AsyncSession]) -> None:
        self.settings = Settings(log_file_enabled=False, startup_dependency_checks=False)
        self.session_factory = factory
        self.object_store = MemoryObjectStore()
        self.coordinator = MemoryCoordinator()
        self.enqueued: list[str] = []

    async def enqueue_run(self, run_id: str) -> object:
        self.enqueued.append(run_id)
        return object()


def _sqlite_engine(path: Path) -> AsyncEngine:
    # LangGraph Send 会并发打开多个事务；文件数据库可为每个 AsyncSession 提供
    # 独立连接，避免 StaticPool 单连接在测试中交叉提交。
    engine = create_async_engine(
        f"sqlite+aiosqlite:///{path}",
        connect_args={"timeout": 30},
    )

    @event.listens_for(engine.sync_engine, "connect")
    def enable_foreign_keys(dbapi_connection: Any, connection_record: Any) -> None:
        del connection_record
        cursor = dbapi_connection.cursor()
        cursor.execute("PRAGMA foreign_keys=ON")
        cursor.close()

    return engine


@pytest.mark.asyncio
async def test_replay_demo_completes_without_provider_key(tmp_path: Path) -> None:
    engine = _sqlite_engine(tmp_path / "demo.sqlite3")
    async with engine.begin() as connection:
        await connection.run_sync(Base.metadata.create_all)
    factory = async_sessionmaker(engine, expire_on_commit=False)
    container = FakeContainer(factory)
    async with factory() as session:
        run = await DemoService(container).create(session)  # type: ignore[arg-type]

    service = WorkflowService(container)  # type: ignore[arg-type]
    graph = build_run_graph(service, InMemorySaver())
    result: dict[str, Any] = await graph.ainvoke(
        {"run_id": run.id, "completed_attempt_ids": []},
        config={"configurable": {"thread_id": run.id}},
    )

    async with factory() as session:
        stored_run = await session.get(RunModel, run.id)
        report = await session.scalar(select(ReportModel).where(ReportModel.run_id == run.id))
        attempts = list(
            (
                await session.scalars(
                    select(AttemptModel).where(AttemptModel.run_id == run.id)
                )
            ).all()
        )
        events = list(
            (
                await session.scalars(
                    select(RunEventModel)
                    .where(
                        RunEventModel.run_id == run.id,
                        RunEventModel.event_type == "attempt.finished",
                    )
                    .order_by(RunEventModel.sequence)
                )
            ).all()
        )
        provider_artifacts = list(
            (
                await session.scalars(
                    select(ArtifactModel).where(
                        ArtifactModel.run_id == run.id,
                        ArtifactModel.kind == "provider_raw_response",
                    )
                )
            ).all()
        )
    assert stored_run is not None and stored_run.status == "completed"
    assert report is not None
    assert report.decision_json["recommended_candidate_id"] == "balanced"
    assert report.decision_json["operational_metrics"]["balanced"]["json_parse_rate"] == 1
    assert (
        report.decision_json["operational_metrics"]["cheap-invalid"]["schema_pass_rate"]
        == 0
    )
    assert report.decision_json["cost_accounting"]["candidates"]["balanced"]["warmup"] == {
        "request_count": 1,
        "total_cost_usd": 0.002,
        "cost_source": "actual",
    }
    assert report.decision_json["cost_accounting"]["candidates"]["balanced"][
        "candidate_inference"
    ] == {
        "request_count": 9,
        "total_cost_usd": 0.018,
        "cost_source": "actual",
    }
    assert provider_artifacts
    assert provider_artifacts[0].metadata_json["provider_metadata"] == {
        "fixture": "retail-demo-v2"
    }
    assert report.decision_json["provider_routing"]["balanced"] == {
        "actual_providers": ["replay"],
        "structured_output_modes": ["replay"],
        "metadata_recorded_count": 10,
        "adapter_metadata_keys": ["fixture"],
        "cache_statuses": [],
        "structured_output_fallbacks": [],
        "openrouter_route_observations": [],
    }
    case_results = stored_run.summary_json["cases"]
    assert len(case_results) == 6
    assert case_results == sorted(
        case_results,
        key=lambda item: (item["case_id"], item["candidate_id"]),
    )
    assert all(item["repeat_index"] == 0 for item in case_results)
    balanced_case = next(
        item
        for item in case_results
        if item["case_id"] == "hoodie-1" and item["candidate_id"] == "balanced"
    )
    invalid_case = next(
        item
        for item in case_results
        if item["case_id"] == "hoodie-1" and item["candidate_id"] == "cheap-invalid"
    )
    assert balanced_case["status"] == "passed"
    assert balanced_case["schema_passed"] is True
    assert balanced_case["critical_rules_passed"] is True
    assert invalid_case["status"] == "failed"
    assert invalid_case["schema_passed"] is False
    assert invalid_case["critical_rules_passed"] is False

    failures = stored_run.summary_json["failures"]
    assert len(failures) == 9
    assert stored_run.summary_json["failure_summary"] == {
        "total": 9,
        "returned": 9,
        "limit": 100,
        "truncated": False,
    }
    assert failures == sorted(
        failures,
        key=lambda item: (
            item["case_id"],
            item["candidate_id"],
            item["repeat_index"],
            item["attempt_id"],
        ),
    )
    first_failure = failures[0]
    assert first_failure["id"] == first_failure["attempt_id"]
    assert first_failure["candidate_name"] == "Replay Cheap Invalid"
    assert first_failure["failure_type"] == "Schema failure"
    assert first_failure["attempt"] == first_failure["repeat_index"] + 1
    assert first_failure["output"] == {"color": "navy"}
    assert first_failure["parsed_output"] == first_failure["output"]
    assert first_failure["image_url"].endswith(
        f"/runs/{run.id}/attempts/{first_failure['attempt_id']}/images/0"
    )
    assert first_failure["evaluation_summary"]["schema"]["passed"] is False
    assert first_failure["evaluation_summary"]["schema"]["errors"]
    assert first_failure["evaluation_summary"]["critical_rules"] == [
        {
            "rule_id": "category_required",
            "passed": False,
            "description": "category 必须是 hoodie",
            "result": False,
        }
    ]
    assert result["report_id"] == report.id
    assert container.enqueued == [run.id]
    warmup_by_id = {attempt.id: attempt.warmup for attempt in attempts}
    completion_order = [
        warmup_by_id[str(event.payload_json["attempt_id"])] for event in events
    ]
    assert completion_order[:2] == [True, True]
    assert all(not warmup for warmup in completion_order[2:])

    app = create_app(
        container.settings,
        container=container,  # type: ignore[arg-type]
        run_startup_checks=False,
    )
    # httpx.ASGITransport 不执行 lifespan；测试显式注入同一个依赖替身。
    app.state.container = container
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
        image = await client.get(first_failure["image_url"])
        assert image.status_code == 200
        assert image.headers["content-type"] == "image/png"
        assert image.headers["cache-control"] == "private, no-store"
        assert image.headers["x-content-type-options"] == "nosniff"
        assert image.content.startswith(b"\x89PNG\r\n\x1a\n")
        assert len(image.content) > 100_000

        missing_index = await client.get(
            f"/api/v1/runs/{run.id}/attempts/{first_failure['attempt_id']}/images/1"
        )
        assert missing_index.status_code == 404
        assert missing_index.json()["code"] == 40461

        async with factory() as session:
            other_run = await DemoService(container).create(session)  # type: ignore[arg-type]
        cross_run = await client.get(
            f"/api/v1/runs/{other_run.id}/attempts/{first_failure['attempt_id']}/images/0"
        )
        assert cross_run.status_code == 404
        assert cross_run.json()["code"] == 40460
    await engine.dispose()


@pytest.mark.asyncio
async def test_ambiguous_inflight_attempt_is_not_invoked_again(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    engine = _sqlite_engine(tmp_path / "uncertain.sqlite3")
    async with engine.begin() as connection:
        await connection.run_sync(Base.metadata.create_all)
    factory = async_sessionmaker(engine, expire_on_commit=False)
    container = FakeContainer(factory)
    async with factory() as session:
        run = await DemoService(container).create(session)  # type: ignore[arg-type]

    service = WorkflowService(container)  # type: ignore[arg-type]
    attempt_id = (await service.plan_attempts(run.id))["scored_attempt_ids"][0]
    await service.prepare_attempt(run.id, attempt_id)
    async with factory() as session:
        attempt = await session.get(AttemptModel, attempt_id)
        assert attempt is not None
        attempt.stage = "invoking"
        await session.commit()

    # 模拟 checkpoint 从 Attempt 子图起点重放；prepare 不能把 in-flight 哨兵降级。
    await service.prepare_attempt(run.id, attempt_id)

    def provider_must_not_be_built(candidate: object) -> object:
        raise AssertionError(f"恢复时不应重新调用 Provider: {candidate}")

    monkeypatch.setattr(service, "_adapter", provider_must_not_be_built)
    result = await service.invoke_provider(run.id, attempt_id)
    persisted = await service.persist_attempt(run.id, attempt_id)

    async with factory() as session:
        attempt = await session.get(AttemptModel, attempt_id)
        stored_run = await session.get(RunModel, run.id)
        events = list(
            (
                await session.scalars(
                    select(RunEventModel).where(
                        RunEventModel.run_id == run.id,
                        RunEventModel.event_type == "attempt.finished",
                    )
                )
            ).all()
        )
    assert result["status"] == "uncertain"
    assert persisted["status"] == "uncertain"
    assert attempt is not None
    assert attempt.status == "uncertain"
    assert attempt.error_type == "ambiguous_provider_state"
    assert stored_run is not None and stored_run.summary_json["progress_completed"] == 1
    assert [event.payload_json["attempt_id"] for event in events] == [attempt_id]
    await engine.dispose()


@pytest.mark.asyncio
async def test_human_review_id_is_persisted_for_page_refresh(tmp_path: Path) -> None:
    engine = _sqlite_engine(tmp_path / "review.sqlite3")
    async with engine.begin() as connection:
        await connection.run_sync(Base.metadata.create_all)
    factory = async_sessionmaker(engine, expire_on_commit=False)
    container = FakeContainer(factory)
    async with factory() as session:
        run = await DemoService(container).create(session)  # type: ignore[arg-type]
        stored_run = await session.get(RunModel, run.id)
        assert stored_run is not None
        experiment = dict(stored_run.snapshot_json["experiment"])
        experiment["human_review"] = True
        stored_run.snapshot_json = {**stored_run.snapshot_json, "experiment": experiment}
        await session.commit()

    service = WorkflowService(container)  # type: ignore[arg-type]
    graph = build_run_graph(service, InMemorySaver())
    paused: dict[str, Any] = await graph.ainvoke(
        {"run_id": run.id, "completed_attempt_ids": []},
        config={"configurable": {"thread_id": run.id}},
    )

    async with factory() as session:
        stored_run = await session.get(RunModel, run.id)
        review = await session.get(
            ReviewModel,
            str(stored_run.summary_json["review_id"]) if stored_run is not None else "",
        )
    assert paused["__interrupt__"]
    assert stored_run is not None and stored_run.status == "waiting_review"
    assert stored_run.summary_json["review_id"]
    assert stored_run.summary_json["review_status"] == "pending"
    assert review is not None
    prompt = review.prompt_json
    assert len(prompt["cases"]) == 3
    assert prompt["cases"][0]["image_url"].startswith(
        f"/api/v1/runs/{run.id}/attempts/"
    )
    serialized_prompt = json.dumps(prompt, ensure_ascii=False)
    assert "balanced" not in serialized_prompt
    assert "cheap-invalid" not in serialized_prompt

    async with factory() as session:
        cancelled = await RunService(container).cancel(session, run.id)  # type: ignore[arg-type]
    async with factory() as session:
        stored_run = await session.get(RunModel, run.id)
    assert cancelled.status.value == "cancelled"
    assert cancelled.cancel_requested is True
    assert stored_run is not None and stored_run.status == "cancelled"
    assert stored_run.summary_json["review_status"] == "cancelled"
    await engine.dispose()
