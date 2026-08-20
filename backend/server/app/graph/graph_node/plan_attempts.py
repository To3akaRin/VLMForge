from __future__ import annotations

from collections.abc import Callable, Coroutine
from typing import Any

from app.graph.observability import observe_node
from app.graph.state import RunGraphState
from app.services.workflow import WorkflowService


def make_plan_attempts(
    service: WorkflowService,
) -> Callable[[RunGraphState], Coroutine[Any, Any, RunGraphState]]:
    async def plan_attempts(state: RunGraphState) -> RunGraphState:
        async with observe_node("plan_attempts", state):
            plan = await service.plan_attempts(state["run_id"])
            return {
                "status": "running",
                "attempt_ids": plan["attempt_ids"],
                "warmup_attempt_ids": plan["warmup_attempt_ids"],
                "scored_attempt_ids": plan["scored_attempt_ids"],
                "progress_total": len(plan["attempt_ids"]),
            }

    return plan_attempts
