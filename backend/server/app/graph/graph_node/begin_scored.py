from __future__ import annotations

from collections.abc import Callable, Coroutine
from typing import Any

from app.graph.observability import observe_node
from app.graph.state import RunGraphState


def make_begin_scored() -> Callable[[RunGraphState], Coroutine[Any, Any, RunGraphState]]:
    """Warm-up Send 的 fan-in 屏障；之后才允许调度正式矩阵。"""

    async def begin_scored(state: RunGraphState) -> RunGraphState:
        async with observe_node("begin_scored", state):
            return {"attempt_ids": list(state.get("scored_attempt_ids", []))}

    return begin_scored
