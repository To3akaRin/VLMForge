from __future__ import annotations

from collections.abc import Callable, Coroutine
from typing import Any

from app.graph.observability import observe_node
from app.graph.state import AttemptGraphState
from app.services.workflow import WorkflowService


def make_prepare_attempt(
    service: WorkflowService,
) -> Callable[[AttemptGraphState], Coroutine[Any, Any, AttemptGraphState]]:
    async def prepare_attempt(state: AttemptGraphState) -> AttemptGraphState:
        async with observe_node("prepare_attempt", state):
            result = await service.prepare_attempt(state["run_id"], state["attempt_id"])
            return {"attempt_status": str(result["status"])}

    return prepare_attempt
