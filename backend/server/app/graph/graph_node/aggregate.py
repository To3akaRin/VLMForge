from __future__ import annotations

from collections.abc import Callable, Coroutine
from typing import Any

from app.graph.observability import observe_node
from app.graph.state import RunGraphState
from app.services.workflow import WorkflowService


def make_aggregate(
    service: WorkflowService,
) -> Callable[[RunGraphState], Coroutine[Any, Any, RunGraphState]]:
    async def aggregate(state: RunGraphState) -> RunGraphState:
        async with observe_node("aggregate", state):
            metrics = await service.aggregate(state["run_id"])
            return {
                "status": "aggregating",
                "candidate_metrics": metrics,
                "progress_completed": len(state.get("completed_attempt_ids", [])),
            }

    return aggregate
