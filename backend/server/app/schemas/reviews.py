from __future__ import annotations

from datetime import datetime
from typing import Any

from pydantic import BaseModel, Field


class ReviewTask(BaseModel):
    id: str
    review_key: str
    status: str
    prompt: dict[str, Any]
    response: dict[str, Any] | None = None
    created_at: datetime
    completed_at: datetime | None = None


class ReviewDecision(BaseModel):
    case_id: str = Field(min_length=1, max_length=160)
    winner_option_id: str = Field(min_length=1, max_length=64)
    note: str | None = Field(default=None, max_length=1000)


class ReviewResumeRequest(BaseModel):
    decisions: list[ReviewDecision] = Field(min_length=1, max_length=1000)


class ReviewResumeResult(BaseModel):
    run_id: str
    accepted: int
    resumed: bool
