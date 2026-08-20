from __future__ import annotations

from collections.abc import Callable, Coroutine
from typing import Any

from app.graph.observability import observe_node
from app.graph.state import RunGraphState
from app.services.workflow import WorkflowService


def make_apply_gates(
    service: WorkflowService,
) -> Callable[[RunGraphState], Coroutine[Any, Any, RunGraphState]]:
    async def apply_gates(state: RunGraphState) -> RunGraphState:
        async with observe_node("apply_gates", state):
            metrics = await service.apply_gates(state["run_id"])
            return {"gated_metrics": metrics}

    return apply_gates
