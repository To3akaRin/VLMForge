from __future__ import annotations

from typing import Literal

from pydantic import BaseModel


class Liveness(BaseModel):
    status: Literal["alive"] = "alive"


class DependencyHealth(BaseModel):
    postgres: bool
    redis: bool
    minio: bool


class Readiness(BaseModel):
    status: Literal["ready", "not_ready"]
    dependencies: DependencyHealth
