from __future__ import annotations

from typing import Any

from langgraph.checkpoint.postgres.aio import AsyncPostgresSaver
from langgraph.types import Command

from app.core.container import AppContainer
from app.core.context import reset_request_id, set_request_id
from app.graph.builder import build_run_graph
from app.services.workflow import WorkflowService


async def execute_run_job(ctx: dict[str, Any], run_id: str) -> None:
    container: AppContainer = ctx["container"]
    token = set_request_id(f"run:{run_id}")
    service = WorkflowService(container)
    try:
        async with AsyncPostgresSaver.from_conn_string(
            container.settings.checkpoint_database_url
        ) as checkpointer:
            await checkpointer.setup()
            graph = build_run_graph(service, checkpointer)
            config = {"configurable": {"thread_id": run_id}}
            snapshot = await graph.aget_state(config)
            graph_input = (
                None
                if snapshot.values
                else {"run_id": run_id, "completed_attempt_ids": []}
            )
            await graph.ainvoke(graph_input, config=config)
    except Exception as exc:
        await service.fail_run(run_id, exc)
        raise
    finally:
        reset_request_id(token)


async def resume_run_job(
    ctx: dict[str, Any], run_id: str, resume_payload: dict[str, Any]
) -> None:
    container: AppContainer = ctx["container"]
    token = set_request_id(f"review:{run_id}")
    service = WorkflowService(container)
    try:
        async with AsyncPostgresSaver.from_conn_string(
            container.settings.checkpoint_database_url
        ) as checkpointer:
            await checkpointer.setup()
            graph = build_run_graph(service, checkpointer)
            config = {"configurable": {"thread_id": run_id}}
            await graph.ainvoke(Command(resume=resume_payload), config=config)
    except Exception as exc:
        await service.fail_run(run_id, exc)
        raise
    finally:
        reset_request_id(token)
