"""稳定的业务异常与 FastAPI 异常处理。"""

from __future__ import annotations

from typing import Any

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException

from app.core.logging import logger


class BusinessException(Exception):
    def __init__(
        self,
        code: int,
        msg: str,
        *,
        http_status: int = 400,
        details: dict[str, Any] | None = None,
    ) -> None:
        super().__init__(msg)
        self.code = code
        self.msg = msg
        self.http_status = http_status
        self.details = details


def _error_payload(
    request: Request,
    *,
    code: int,
    msg: str,
    details: dict[str, Any] | list[Any] | None = None,
) -> dict[str, Any]:
    data: dict[str, Any] = {"request_id": getattr(request.state, "request_id", "unknown")}
    if details is not None:
        data["details"] = details
    return {"code": code, "status": False, "msg": msg, "data": data}


def register_exception_handlers(app: FastAPI) -> None:
    @app.exception_handler(StarletteHTTPException)
    async def handle_http(request: Request, exc: StarletteHTTPException) -> JSONResponse:
        messages = {
            404: "接口不存在",
            405: "请求方法不允许",
            413: "请求体过大",
            415: "不支持的媒体类型",
        }
        return JSONResponse(
            status_code=exc.status_code,
            headers=exc.headers,
            content=_error_payload(
                request,
                code=exc.status_code * 100,
                msg=messages.get(exc.status_code, "HTTP 请求失败"),
            ),
        )

    @app.exception_handler(BusinessException)
    async def handle_business(request: Request, exc: BusinessException) -> JSONResponse:
        logger.warning("业务请求失败 code={} msg={}", exc.code, exc.msg)
        return JSONResponse(
            status_code=exc.http_status,
            content=_error_payload(request, code=exc.code, msg=exc.msg, details=exc.details),
        )

    @app.exception_handler(RequestValidationError)
    async def handle_validation(request: Request, exc: RequestValidationError) -> JSONResponse:
        safe_errors = [
            {"loc": list(item["loc"]), "msg": item["msg"], "type": item["type"]}
            for item in exc.errors()
        ]
        return JSONResponse(
            status_code=422,
            content=_error_payload(
                request,
                code=42200,
                msg="请求参数校验失败",
                details=safe_errors,
            ),
        )

    @app.exception_handler(Exception)
    async def handle_unknown(request: Request, exc: Exception) -> JSONResponse:
        logger.exception("未处理的系统异常: {}", type(exc).__name__)
        return JSONResponse(
            status_code=500,
            content=_error_payload(request, code=50000, msg="服务内部错误"),
        )
