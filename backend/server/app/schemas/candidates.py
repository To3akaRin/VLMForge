from __future__ import annotations

from typing import Any

from pydantic import BaseModel, ConfigDict, Field
from vlmforge.domain.models import CandidateSpec


class CandidatePreflightRequest(BaseModel):
    model_config = ConfigDict(populate_by_name=True)

    candidate: CandidateSpec
    json_schema: dict[str, Any] | None = Field(default=None, alias="schema")


class CandidatePreflightResult(BaseModel):
    valid: bool
    adapter: str
    model: str
    api_key_configured: bool
    structured_output_mode: str
    unsupported_schema_keywords: list[str] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)
