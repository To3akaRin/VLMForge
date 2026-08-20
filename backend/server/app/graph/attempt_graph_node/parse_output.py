from __future__ import annotations

from collections.abc import Callable, Coroutine
from typing import Any

from app.graph.observability import observe_node
from app.graph.state import AttemptGraphState
from app.services.workflow import WorkflowService


def make_parse_output(
    service: WorkflowService,
) -> Callable[[AttemptGraphState], Coroutine[Any, Any, AttemptGraphState]]:
    async def parse_output(state: AttemptGraphState) -> AttemptGraphState:
        async with observe_node("parse_output", state):
            result = await service.parse_output(state["run_id"], state["attempt_id"])
            return {
                "attempt_status": str(result["status"]),
                "error": str(result["error"]) if result.get("error") else None,
            }

    return parse_output
