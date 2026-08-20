from __future__ import annotations

from datetime import datetime

from pydantic import BaseModel, Field
from vlmforge.domain.models import DatasetCase, DatasetManifest


class DatasetSummary(BaseModel):
    id: str
    name: str
    version: str
    description: str
    digest: str
    case_count: int
    created_at: datetime


class DatasetDetail(DatasetSummary):
    manifest: DatasetManifest
    cases: list[DatasetCase]


class DatasetImportOptions(BaseModel):
    replace_existing: bool = False


class DatasetValidationResult(BaseModel):
    valid: bool
    manifest: DatasetManifest
    digest: str
    case_count: int
    image_count: int
    warnings: list[str] = Field(default_factory=list)


class DatasetListQuery(BaseModel):
    pageNo: int = Field(default=1, ge=1)
    pageSize: int = Field(default=20, ge=1, le=100)
