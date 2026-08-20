from __future__ import annotations

from datetime import datetime
from typing import Any

from pydantic import BaseModel, Field
from vlmforge.domain.models import RunStatus


class RunCreate(BaseModel):
    idempotency_key: str | None = Field(default=None, min_length=1, max_length=160)


class RunSummary(BaseModel):
    id: str
    experiment_id: str
    status: RunStatus
    cancelled: bool
    progress_completed: int = 0
    progress_total: int = 0
    error_summary: str | None = None
    created_at: datetime
    started_at: datetime | None = None
    finished_at: datetime | None = None


class RunDetail(RunSummary):
    snapshot: dict[str, Any]
    summary: dict[str, Any]


class RunCancelResult(BaseModel):
    run_id: str
    status: RunStatus
    cancel_requested: bool
