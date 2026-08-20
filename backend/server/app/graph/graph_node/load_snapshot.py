from __future__ import annotations

from collections.abc import Callable, Coroutine
from typing import Any

from app.graph.observability import observe_node
from app.graph.state import RunGraphState
from app.services.workflow import WorkflowService


def make_load_snapshot(
    service: WorkflowService,
) -> Callable[[RunGraphState], Coroutine[Any, Any, RunGraphState]]:
    async def load_snapshot(state: RunGraphState) -> RunGraphState:
        async with observe_node("load_snapshot", state):
            result = await service.load_snapshot(state["run_id"])
            return {
                "status": str(result["status"]),
                "human_review": bool(result["human_review"]),
            }

    return load_snapshot
