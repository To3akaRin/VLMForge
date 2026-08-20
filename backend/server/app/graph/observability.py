from __future__ import annotations

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from time import perf_counter

from app.core.logging import logger
from app.graph.state import AttemptGraphState, RunGraphState


@asynccontextmanager
async def observe_node(
    name: str, state: RunGraphState | AttemptGraphState
) -> AsyncIterator[None]:
    started = perf_counter()
    logger.info(
        "LangGraph节点开始 node={} run_id={} attempt_id={}",
        name,
        state.get("run_id"),
        state.get("attempt_id"),
    )
    try:
        yield
    except Exception:
        logger.exception(
            "LangGraph节点失败 node={} run_id={} attempt_id={}",
            name,
            state.get("run_id"),
            state.get("attempt_id"),
        )
        raise
    finally:
        logger.info(
            "LangGraph节点结束 node={} run_id={} elapsed_ms={:.2f}",
            name,
            state.get("run_id"),
            (perf_counter() - started) * 1000,
        )
