"""无需 API Key 的确定性 Replay Adapter。"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from vlmforge.domain.models import AdapterKind, CandidateSpec, CostSource, Usage
from vlmforge.evaluation import canonical_json
from vlmforge.providers.types import (
    AdapterValidation,
    ModelCapability,
    ProviderConfigurationError,
    ProviderRequest,
    ProviderResponse,
)


class ReplayAdapter:
    """从已录制且可提交的夹具读取响应。"""

    def __init__(self, records: dict[str, list[dict[str, Any]]]) -> None:
        self._records = records

    @classmethod
    def from_file(cls, path: str | Path) -> ReplayAdapter:
        try:
            raw = json.loads(Path(path).read_text(encoding="utf-8"))
        except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
            raise ProviderConfigurationError("invalid_replay_fixture", "Replay 夹具无效") from exc
        if not isinstance(raw, dict) or not all(isinstance(value, list) for value in raw.values()):
            raise ProviderConfigurationError(
                "invalid_replay_fixture", "Replay 夹具顶层必须是候选 ID 到响应数组的映射"
            )
        return cls(raw)

    @property
    def kind(self) -> AdapterKind:
        return AdapterKind.REPLAY

    async def discover(self, candidate: CandidateSpec) -> list[ModelCapability]:
        return [
            ModelCapability(model=model, provider_name="replay")
            for model in sorted(self._records)
        ]

    async def validate(
        self, candidate: CandidateSpec, schema: dict[str, Any]
    ) -> AdapterValidation:
        errors: list[str] = []
        if candidate.adapter is not AdapterKind.REPLAY:
            errors.append("adapter_kind_mismatch")
        if candidate.id not in self._records:
            errors.append("replay_candidate_missing")
        return AdapterValidation(
            valid=not errors,
            errors=tuple(errors),
            effective_structured_output_mode="replay",
        )

    async def invoke(self, request: ProviderRequest) -> ProviderResponse:
        candidate = request.candidate
        if candidate.adapter is not AdapterKind.REPLAY:
            raise ProviderConfigurationError("adapter_kind_mismatch", "候选不是 Replay 类型")
        records = self._records.get(candidate.id)
        if not records:
            raise ProviderConfigurationError(
                "replay_candidate_missing", f"Replay 中不存在候选: {candidate.id}"
            )
        if request.replay_index < 0 or request.replay_index >= len(records):
            raise ProviderConfigurationError(
                "replay_index_missing", f"Replay 响应序号不存在: {request.replay_index}"
            )
        record = records[request.replay_index]
        content = record.get("content")
        if isinstance(content, dict):
            raw_text = canonical_json(content)
        elif isinstance(content, str):
            raw_text = content
        else:
            raise ProviderConfigurationError(
                "invalid_replay_content", "Replay content 必须是 JSON 对象或字符串"
            )
        raw_usage = record.get("usage")
        usage_raw: dict[str, Any] = raw_usage if isinstance(raw_usage, dict) else {}
        cost = usage_raw.get("cost_usd")
        usage = Usage(
            prompt_tokens=usage_raw.get("prompt_tokens"),
            completion_tokens=usage_raw.get("completion_tokens"),
            total_tokens=usage_raw.get("total_tokens"),
            cost_usd=cost,
            cost_source=CostSource.ACTUAL if cost is not None else CostSource.UNKNOWN,
        )
        raw_metadata = record.get("metadata")
        metadata: dict[str, Any] = (
            raw_metadata if isinstance(raw_metadata, dict) else {}
        )
        return ProviderResponse(
            raw_text=raw_text,
            usage=usage,
            provider_request_id=str(record["id"]) if record.get("id") is not None else None,
            provider_name="replay",
            latency_ms=float(record.get("latency_ms", 0)),
            structured_output_mode="replay",
            metadata=dict(metadata),
        )


__all__ = ["ReplayAdapter"]
