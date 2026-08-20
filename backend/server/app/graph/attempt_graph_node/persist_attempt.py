from __future__ import annotations

from collections.abc import Callable, Coroutine
from typing import Any

from app.graph.observability import observe_node
from app.graph.state import AttemptGraphState
from app.services.workflow import WorkflowService


def make_persist_attempt(
    service: WorkflowService,
) -> Callable[[AttemptGraphState], Coroutine[Any, Any, AttemptGraphState]]:
    async def persist_attempt(state: AttemptGraphState) -> AttemptGraphState:
        async with observe_node("persist_attempt", state):
            result = await service.persist_attempt(state["run_id"], state["attempt_id"])
            return {
                "attempt_status": str(result["status"]),
                "completed_attempt_ids": [state["attempt_id"]],
            }

    return persist_attempt
