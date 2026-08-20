from __future__ import annotations

import asyncio
import json
from collections.abc import AsyncIterator
from typing import Annotated, Any

from fastapi import APIRouter, Header, Path, Request, Response
from sse_starlette.sse import EventSourceResponse

from app.core.dependencies import ContainerDep, SessionDep
from app.core.responses import ApiResponse, ok
from app.repositories.runs import RunRepository
from app.schemas.runs import RunCancelResult, RunCreate, RunDetail
from app.services.runs import TERMINAL_RUN_STATUSES, RunService

router = APIRouter(tags=["Runs"])


@router.post(
    "/experiments/{experiment_id}/runs",
    response_model=ApiResponse[RunDetail],
    summary="冻结实验快照并启动后台运行",
)
async def create_run(
    experiment_id: str,
    request: RunCreate,
    session: SessionDep,
    container: ContainerDep,
) -> ApiResponse[RunDetail]:
    result = await RunService(container).create(session, experiment_id, request.idempotency_key)
    return ok(result, "运行已入队")


@router.get("/runs/{run_id}", response_model=ApiResponse[RunDetail], summary="查询运行状态")
async def get_run(
    run_id: str, session: SessionDep, container: ContainerDep
) -> ApiResponse[RunDetail]:
    return ok(await RunService(container).get(session, run_id))


@router.post(
    "/runs/{run_id}/cancel",
    response_model=ApiResponse[RunCancelResult],
    summary="请求取消尚未发出的 Attempt",
)
async def cancel_run(
    run_id: str, session: SessionDep, container: ContainerDep
) -> ApiResponse[RunCancelResult]:
    return ok(await RunService(container).cancel(session, run_id), "取消请求已记录")


@router.get(
    "/runs/{run_id}/attempts/{attempt_id}/images/{image_index}",
    response_class=Response,
    responses={
        200: {
            "content": {
                "image/png": {},
                "image/jpeg": {},
                "image/webp": {},
            },
            "description": "数据集原始图片",
        }
    },
    summary="读取当前运行中指定 Attempt 的原始图片",
)
async def get_attempt_image(
    run_id: str,
    attempt_id: str,
    image_index: Annotated[int, Path(ge=0)],
    session: SessionDep,
    container: ContainerDep,
) -> Response:
    content, media_type = await RunService(container).attempt_image(
        session,
        run_id,
        attempt_id,
        image_index,
    )
    return Response(
        content=content,
        media_type=media_type,
        headers={
            "Cache-Control": "private, no-store",
            "X-Content-Type-Options": "nosniff",
        },
    )


@router.get("/runs/{run_id}/events", summary="订阅运行事件并支持 Last-Event-ID 重放")
async def run_events(
    run_id: str,
    request: Request,
    session: SessionDep,
    container: ContainerDep,
    last_event_id: Annotated[str | None, Header(alias="Last-Event-ID")] = None,
) -> EventSourceResponse:
    await RunService(container).get(session, run_id)
    try:
        start_sequence = max(0, int(last_event_id or "0"))
    except ValueError:
        start_sequence = 0

    async def stream() -> AsyncIterator[dict[str, Any]]:
        cursor = start_sequence
        pubsub = container.redis.pubsub()
        await pubsub.subscribe(container.coordinator.event_channel(run_id))
        last_heartbeat = asyncio.get_running_loop().time()
        try:
            while not await request.is_disconnected():
                async with container.session_factory() as event_session:
                    rows = await RunRepository(event_session).events_after(run_id, cursor)
                if rows:
                    terminal_seen = False
                    for row in rows:
                        cursor = row.sequence
                        payload = RunService._event(row).model_dump(mode="json")
                        yield {
                            "id": str(row.sequence),
                            "event": row.event_type,
                            "data": json.dumps(payload, ensure_ascii=False),
                        }
                        terminal_seen = terminal_seen or row.status in TERMINAL_RUN_STATUSES
                    if terminal_seen:
                        return
                    continue
                await pubsub.get_message(
                    ignore_subscribe_messages=True,
                    timeout=container.settings.sse_poll_seconds,
                )
                now = asyncio.get_running_loop().time()
                if now - last_heartbeat >= container.settings.sse_heartbeat_seconds:
                    last_heartbeat = now
                    yield {"comment": "keepalive"}
        finally:
            await pubsub.unsubscribe(container.coordinator.event_channel(run_id))
            await pubsub.aclose()  # type: ignore[no-untyped-call]

    return EventSourceResponse(stream(), ping=None)
