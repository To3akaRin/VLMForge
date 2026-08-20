"""请求与后台任务追踪上下文。"""

from __future__ import annotations

from contextvars import ContextVar, Token
from uuid import uuid4

request_id_ctx_var: ContextVar[str] = ContextVar("request_id", default="system")


def set_request_id(request_id: str | None = None) -> Token[str]:
    return request_id_ctx_var.set(request_id or str(uuid4()))


def reset_request_id(token: Token[str]) -> None:
    request_id_ctx_var.reset(token)
