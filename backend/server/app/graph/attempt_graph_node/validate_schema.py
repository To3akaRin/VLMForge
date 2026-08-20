from __future__ import annotations

from collections.abc import Callable, Coroutine
from typing import Any

from app.graph.observability import observe_node
from app.graph.state import AttemptGraphState
from app.services.workflow import WorkflowService


def make_validate_schema(
    service: WorkflowService,
) -> Callable[[AttemptGraphState], Coroutine[Any, Any, AttemptGraphState]]:
    async def validate_schema(state: AttemptGraphState) -> AttemptGraphState:
        async with observe_node("validate_schema", state):
            result = await service.evaluate_schema(state["run_id"], state["attempt_id"])
            return {"attempt_status": str(result["status"])}

    return validate_schema
