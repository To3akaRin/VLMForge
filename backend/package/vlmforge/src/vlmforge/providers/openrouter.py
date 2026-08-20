"""带固定路由、隐私、缓存与 Router Metadata 约束的 OpenRouter Adapter。"""

from __future__ import annotations

from typing import Any

import httpx

from vlmforge.domain.models import AdapterKind, CandidateSpec
from vlmforge.providers.openai_compatible import OpenAICompatibleAdapter
from vlmforge.providers.types import (
    AdapterValidation,
)


class OpenRouterAdapter(OpenAICompatibleAdapter):
    @property
    def kind(self) -> AdapterKind:
        return AdapterKind.OPENROUTER

    def _base_url(self, candidate: CandidateSpec) -> str:
        return "https://openrouter.ai/api/v1"

    def _requires_base_url(self) -> bool:
        return False

    def _request_headers(self, candidate: CandidateSpec) -> dict[str, str]:
        headers = self._headers(candidate)
        headers.update(
            {
                "X-OpenRouter-Metadata": "enabled",
                "X-OpenRouter-Cache": "false",
            }
        )
        return headers

    def _provider_payload(self, candidate: CandidateSpec) -> dict[str, Any]:
        return {
            "order": candidate.provider_order,
            "allow_fallbacks": False,
            "require_parameters": True,
            "data_collection": "deny",
        }

    def _metadata(self, payload: dict[str, Any], response: httpx.Response) -> dict[str, Any]:
        metadata: dict[str, Any] = {}
        router = payload.get("openrouter_metadata")
        if isinstance(router, dict):
            metadata["openrouter_metadata"] = router
        generation_id = response.headers.get("X-Generation-Id")
        if generation_id:
            metadata["generation_id"] = generation_id
        cache_status = response.headers.get("X-OpenRouter-Cache-Status")
        if cache_status:
            metadata["cache_status"] = cache_status
        return metadata

    async def validate(
        self, candidate: CandidateSpec, schema: dict[str, Any]
    ) -> AdapterValidation:
        base = await super().validate(candidate, schema)
        errors = [error for error in base.errors if error != "base_url_missing"]
        warnings = list(base.warnings)
        if candidate.allow_fallbacks:
            errors.append("openrouter_fallbacks_must_be_disabled")
        if not candidate.disable_cache:
            errors.append("openrouter_cache_must_be_disabled")
        if candidate.data_collection != "deny":
            errors.append("openrouter_data_collection_must_be_denied")
        if not candidate.provider_order:
            errors.append("openrouter_provider_order_required")
        elif len(candidate.provider_order) != 1:
            errors.append("openrouter_single_provider_required")
        return AdapterValidation(
            valid=not errors,
            errors=tuple(errors),
            warnings=tuple(warnings),
            effective_structured_output_mode=base.effective_structured_output_mode,
        )


__all__ = ["OpenRouterAdapter"]
