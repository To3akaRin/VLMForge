from __future__ import annotations

from collections.abc import Callable, Coroutine
from typing import Any

from app.graph.observability import observe_node
from app.graph.state import RunGraphState
from app.services.workflow import WorkflowService


def make_publish_report(
    service: WorkflowService,
) -> Callable[[RunGraphState], Coroutine[Any, Any, RunGraphState]]:
    async def publish_report(state: RunGraphState) -> RunGraphState:
        async with observe_node("publish_report", state):
            report_id = await service.publish_report(state["run_id"])
            return {"status": "completed", "report_id": report_id}

    return publish_report
