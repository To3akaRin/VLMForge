from __future__ import annotations

from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel


class ReportDetail(BaseModel):
    id: str
    run_id: str
    report_digest: str
    decision: dict[str, Any]
    formats: list[str]
    created_at: datetime


class ReportExport(BaseModel):
    format: Literal["json", "markdown", "html", "csv"]
    content_type: str
    filename: str
    content: str
