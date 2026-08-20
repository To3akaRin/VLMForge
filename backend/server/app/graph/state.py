"""检查点中只保存 ID、状态、错误摘要与聚合引用。"""

from __future__ import annotations

import operator
from typing import Annotated, TypedDict

from vlmforge.domain.models import RunGraphState


class AttemptGraphState(TypedDict, total=False):
    run_id: str
    attempt_id: str
    attempt_status: str
    completed_attempt_ids: Annotated[list[str], operator.add]
    error: str | None


__all__ = ["AttemptGraphState", "RunGraphState"]
