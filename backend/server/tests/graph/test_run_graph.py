from __future__ import annotations

from typing import Any

import pytest
from langgraph.checkpoint.memory import InMemorySaver
from langgraph.types import Command

from app.graph.builder import build_run_graph


class FakeWorkflowService:
    def __init__(
        self, *, human_review: bool = False, review_skipped: bool = False
    ) -> None:
        self.human_review = human_review
        self.review_skipped = review_skipped
        self.completed: set[str] = set()
        self.completion_order: list[str] = []
        self.review_prepared = 0

    async def load_snapshot(self, run_id: str) -> dict[str, Any]:
        return {"status": "preflight", "human_review": self.human_review}

    async def preflight(self, run_id: str) -> dict[str, Any]:
        return {"preflight": []}

    async def plan_attempts(self, run_id: str) -> dict[str, list[str]]:
        return {
            "attempt_ids": ["warmup-1", "attempt-1", "attempt-2"],
            "warmup_attempt_ids": ["warmup-1"],
            "scored_attempt_ids": ["attempt-1", "attempt-2"],
        }

    async def prepare_attempt(self, run_id: str, attempt_id: str) -> dict[str, Any]:
        return {"status": "running"}

    async def invoke_provider(self, run_id: str, attempt_id: str) -> dict[str, Any]:
        return {"status": "running"}

    async def parse_output(self, run_id: str, attempt_id: str) -> dict[str, Any]:
        return {"status": "running"}

    async def evaluate_schema(self, run_id: str, attempt_id: str) -> dict[str, Any]:
        return {"status": "running"}

    async def evaluate_rules(self, run_id: str, attempt_id: str) -> dict[str, Any]:
        return {"status": "running"}

    async def evaluate_judge(self, run_id: str, attempt_id: str) -> dict[str, Any]:
        return {"status": "running"}

    async def persist_attempt(self, run_id: str, attempt_id: str) -> dict[str, Any]:
        self.completed.add(attempt_id)
        self.completion_order.append(attempt_id)
        return {
            "status": "succeeded",
            "completed": len(self.completed),
            "total": 3,
        }

    async def aggregate(self, run_id: str) -> list[dict[str, Any]]:
        return [{"candidate_id": "candidate-1"}]

    async def prepare_review(self, run_id: str) -> dict[str, Any]:
        self.review_prepared += 1
        return {
            "review_id": "review-1",
            "prompt": {"kind": "blind"},
            "skipped": self.review_skipped,
        }

    async def apply_gates(self, run_id: str) -> list[dict[str, Any]]:
        return [{"candidate_id": "candidate-1", "eligible": True}]

    async def compute_pareto(self, run_id: str) -> dict[str, Any]:
        return {"run_id": run_id, "recommended_candidate_id": "candidate-1"}

    async def publish_report(self, run_id: str) -> str:
        return "report-1"


@pytest.mark.asyncio
async def test_graph_fans_out_attempt_subgraph_and_reduces_ids() -> None:
    service = FakeWorkflowService()
    graph = build_run_graph(service, InMemorySaver())  # type: ignore[arg-type]
    config = {"configurable": {"thread_id": "run-1"}}

    result = await graph.ainvoke(
        {"run_id": "run-1", "completed_attempt_ids": []}, config=config
    )

    assert set(result["completed_attempt_ids"]) == {
        "warmup-1",
        "attempt-1",
        "attempt-2",
    }
    assert service.completion_order[0] == "warmup-1"
    assert result["report_id"] == "report-1"
    assert result["status"] == "completed"


@pytest.mark.asyncio
async def test_graph_interrupts_and_resumes_with_same_thread_id() -> None:
    service = FakeWorkflowService(human_review=True)
    graph = build_run_graph(service, InMemorySaver())  # type: ignore[arg-type]
    config = {"configurable": {"thread_id": "run-review"}}

    paused = await graph.ainvoke(
        {"run_id": "run-review", "completed_attempt_ids": []}, config=config
    )
    assert paused["__interrupt__"]

    resumed = await graph.ainvoke(
        Command(resume={"decisions": [{"winner": "candidate-1"}]}), config=config
    )
    assert resumed["report_id"] == "report-1"
    # interrupt 节点恢复时会从头执行；服务端唯一键保证副作用幂等。
    assert service.review_prepared == 2


@pytest.mark.asyncio
async def test_graph_skips_review_interrupt_without_comparable_outputs() -> None:
    service = FakeWorkflowService(human_review=True, review_skipped=True)
    graph = build_run_graph(service, InMemorySaver())  # type: ignore[arg-type]

    result = await graph.ainvoke(
        {"run_id": "run-no-review-options", "completed_attempt_ids": []},
        config={"configurable": {"thread_id": "run-no-review-options"}},
    )

    assert "__interrupt__" not in result
    assert result["report_id"] == "report-1"
