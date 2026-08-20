from __future__ import annotations

import os
from typing import Any

from vlmforge.domain.models import AdapterKind, CandidateSpec, StructuredOutputStrategy

from app.schemas.candidates import CandidatePreflightResult


class CandidateService:
    """不进行付费调用的静态预检；真实能力仍在运行快照中审计。"""

    _POTENTIALLY_UNSUPPORTED = {
        "$dynamicAnchor",
        "$dynamicRef",
        "contentEncoding",
        "contentMediaType",
        "unevaluatedItems",
        "unevaluatedProperties",
    }

    @classmethod
    def _schema_keywords(cls, value: Any) -> set[str]:
        found: set[str] = set()
        if isinstance(value, dict):
            for key, child in value.items():
                if key in cls._POTENTIALLY_UNSUPPORTED:
                    found.add(key)
                found.update(cls._schema_keywords(child))
        elif isinstance(value, list):
            for child in value:
                found.update(cls._schema_keywords(child))
        return found

    def preflight(
        self, candidate: CandidateSpec, schema: dict[str, Any] | None
    ) -> CandidatePreflightResult:
        warnings: list[str] = []
        api_key_configured = candidate.api_key_env is None or bool(
            os.getenv(candidate.api_key_env)
        )
        if candidate.adapter is not AdapterKind.REPLAY and not api_key_configured:
            warnings.append(f"环境变量 {candidate.api_key_env} 尚未配置")
        unsupported = sorted(self._schema_keywords(schema or {}))
        if unsupported and candidate.structured_output is not StructuredOutputStrategy.PROMPT_ONLY:
            warnings.append("Schema 含 Provider 可能不支持的关键字，真实运行前需能力确认")
        if candidate.adapter is AdapterKind.OPENROUTER and not candidate.provider_order:
            warnings.append("未固定 provider_order，候选结果可能混入不同 Provider")
        if candidate.allow_fallbacks:
            warnings.append("allow_fallbacks=true 会破坏候选 Provider 固定性")
        if not candidate.disable_cache:
            warnings.append("缓存开启会污染延迟评测")
        valid = api_key_configured or candidate.adapter is AdapterKind.REPLAY
        if candidate.adapter is AdapterKind.OPENROUTER and not candidate.provider_order:
            valid = False
        if candidate.structured_output is StructuredOutputStrategy.NATIVE_ONLY and unsupported:
            valid = False
        return CandidatePreflightResult(
            valid=valid,
            adapter=candidate.adapter.value,
            model=candidate.model,
            api_key_configured=api_key_configured,
            structured_output_mode=candidate.structured_output.value,
            unsupported_schema_keywords=unsupported,
            warnings=warnings,
        )
