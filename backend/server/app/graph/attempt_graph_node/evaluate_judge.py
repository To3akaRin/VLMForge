from __future__ import annotations

from collections.abc import Callable, Coroutine
from typing import Any

from app.graph.observability import observe_node
from app.graph.state import AttemptGraphState
from app.services.workflow import WorkflowService


def make_evaluate_judge(
    service: WorkflowService,
) -> Callable[[AttemptGraphState], Coroutine[Any, Any, AttemptGraphState]]:
    async def evaluate_judge(state: AttemptGraphState) -> AttemptGraphState:
        async with observe_node("evaluate_judge", state):
            result = await service.evaluate_judge(state["run_id"], state["attempt_id"])
            return {"attempt_status": str(result["status"])}

    return evaluate_judge
