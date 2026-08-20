from __future__ import annotations

from collections.abc import Callable, Coroutine
from typing import Any

from app.graph.observability import observe_node
from app.graph.state import AttemptGraphState
from app.services.workflow import WorkflowService


def make_invoke_provider(
    service: WorkflowService,
) -> Callable[[AttemptGraphState], Coroutine[Any, Any, AttemptGraphState]]:
    async def invoke_provider(state: AttemptGraphState) -> AttemptGraphState:
        async with observe_node("invoke_provider", state):
            result = await service.invoke_provider(state["run_id"], state["attempt_id"])
            return {
                "attempt_status": str(result["status"]),
                "error": str(result["error"]) if result.get("error") else None,
            }

    return invoke_provider
