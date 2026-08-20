from __future__ import annotations

from collections.abc import Callable, Coroutine
from typing import Any

from langgraph.types import interrupt

from app.graph.observability import observe_node
from app.graph.state import RunGraphState
from app.services.workflow import WorkflowService


def make_human_review(
    service: WorkflowService,
) -> Callable[[RunGraphState], Coroutine[Any, Any, RunGraphState]]:
    async def human_review(state: RunGraphState) -> RunGraphState:
        async with observe_node("human_review", state):
            review = await service.prepare_review(state["run_id"])
            review_id = str(review.get("review_id") or "")
            if not review.get("skipped", False):
                # prepare_review 具有唯一键，节点恢复后重跑不会创建重复任务。
                interrupt(
                    {
                        "review_id": review_id,
                        "kind": "blind_candidate_review",
                    }
                )
            result: RunGraphState = {"status": "aggregating"}
            if review_id:
                result["review_id"] = review_id
            return result

    return human_review
