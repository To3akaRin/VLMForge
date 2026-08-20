"""统一 API 响应类型。"""

from __future__ import annotations

from pydantic import BaseModel


class ApiResponse[T](BaseModel):
    code: int = 200
    status: bool = True
    msg: str = "success"
    data: T


class PageData[T](BaseModel):
    pageNo: int
    pageSize: int
    total: int
    list: list[T]


def ok[T](data: T, msg: str = "success") -> ApiResponse[T]:
    return ApiResponse(data=data, msg=msg)
