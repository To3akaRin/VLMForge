from __future__ import annotations

from datetime import datetime

from pydantic import BaseModel
from vlmforge.domain.models import ExperimentSpec


class ExperimentCreate(BaseModel):
    spec: ExperimentSpec


class ExperimentSummary(BaseModel):
    id: str
    name: str
    dataset_id: str
    candidate_count: int
    human_review: bool
    created_at: datetime


class ExperimentDetail(ExperimentSummary):
    spec: ExperimentSpec
