from __future__ import annotations

from collections.abc import Callable, Coroutine
from typing import Any

from app.graph.observability import observe_node
from app.graph.state import RunGraphState
from app.services.workflow import WorkflowService


def make_compute_pareto(
    service: WorkflowService,
) -> Callable[[RunGraphState], Coroutine[Any, Any, RunGraphState]]:
    async def compute_pareto(state: RunGraphState) -> RunGraphState:
        async with observe_node("compute_pareto", state):
            report = await service.compute_pareto(state["run_id"])
            return {"decision_report": report}

    return compute_pareto
