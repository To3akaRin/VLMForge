from __future__ import annotations

from collections.abc import Callable, Coroutine
from typing import Any

from app.graph.observability import observe_node
from app.graph.state import RunGraphState
from app.services.workflow import WorkflowService


def make_preflight(
    service: WorkflowService,
) -> Callable[[RunGraphState], Coroutine[Any, Any, RunGraphState]]:
    async def preflight(state: RunGraphState) -> RunGraphState:
        async with observe_node("preflight", state):
            await service.preflight(state["run_id"])
            return {"status": "preflight"}

    return preflight
