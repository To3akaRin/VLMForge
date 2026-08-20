"""OpenAI Chat Completions 兼容的视觉模型 Adapter。"""

from __future__ import annotations

import asyncio
import base64
import email.utils
import json
import os
import time
from datetime import UTC, datetime
from typing import Any

import httpx

from vlmforge.domain.models import (
    AdapterKind,
    CandidateSpec,
    CostSource,
    StructuredOutputStrategy,
    Usage,
)
from vlmforge.evaluation import canonical_json, inspect_schema_compatibility
from vlmforge.providers.types import (
    AdapterValidation,
    ModelCapability,
    ProviderConfigurationError,
    ProviderRequest,
    ProviderRequestError,
    ProviderResponse,
    ProviderRetryExhaustedError,
    ProviderUncertainError,
    validate_model_capability,
)

_RESERVED_PARAMETERS = {"model", "messages", "stream", "response_format", "provider"}
_RETRYABLE_STATUS = {429, 503}
_MAX_ATTEMPTS = 3


def _endpoint(base_url: str) -> str:
    clean = base_url.rstrip("/")
    return clean if clean.endswith("/chat/completions") else f"{clean}/chat/completions"


def _models_endpoint(base_url: str) -> str:
    clean = base_url.rstrip("/")
    if clean.endswith("/chat/completions"):
        clean = clean[: -len("/chat/completions")]
    return f"{clean}/models"


def _api_key(candidate: CandidateSpec) -> str:
    if candidate.api_key_env is None:
        raise ProviderConfigurationError("api_key_env_missing", "候选未声明 API Key 环境变量")
    value = os.getenv(candidate.api_key_env)
    if not value:
        raise ProviderConfigurationError(
            "api_key_missing", f"环境变量 {candidate.api_key_env} 未配置"
        )
    return value


def _retry_after(response: httpx.Response) -> float:
    value = response.headers.get("Retry-After", "0")
    try:
        return max(0.0, min(float(value), 30.0))
    except ValueError:
        try:
            target = email.utils.parsedate_to_datetime(value)
            if target.tzinfo is None:
                target = target.replace(tzinfo=UTC)
            return max(0.0, min((target - datetime.now(UTC)).total_seconds(), 30.0))
        except (TypeError, ValueError, OverflowError):
            return 0.0


def _safe_error(response: httpx.Response) -> str:
    try:
        payload = response.json()
    except (json.JSONDecodeError, ValueError):
        return f"Provider HTTP {response.status_code}"
    if isinstance(payload, dict):
        error = payload.get("error")
        if isinstance(error, dict):
            message = error.get("message")
            if isinstance(message, str):
                return message[:500]
        if isinstance(error, str):
            return error[:500]
    return f"Provider HTTP {response.status_code}"


def _extract_content(payload: dict[str, Any]) -> str:
    try:
        content = payload["choices"][0]["message"]["content"]
    except (KeyError, IndexError, TypeError) as exc:
        raise ProviderRequestError(
            "invalid_provider_response", "Provider 响应缺少消息内容"
        ) from exc
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        parts = [
            item.get("text", "")
            for item in content
            if isinstance(item, dict) and item.get("type") in {"text", "output_text"}
        ]
        if parts:
            return "".join(str(part) for part in parts)
    raise ProviderRequestError("invalid_provider_response", "Provider 消息内容不是文本")


def _usage(
    payload: dict[str, Any], candidate: CandidateSpec, *, image_count: int
) -> Usage:
    raw_usage = payload.get("usage")
    raw: dict[str, Any] = raw_usage if isinstance(raw_usage, dict) else {}
    cost = raw.get("cost")
    source = CostSource.ACTUAL if isinstance(cost, (int, float)) else CostSource.UNKNOWN
    if cost is None and candidate.pricing_override is not None:
        pricing = candidate.pricing_override
        prompt_tokens = raw.get("prompt_tokens")
        completion_tokens = raw.get("completion_tokens")
        specified = any(
            value is not None
            for value in (
                pricing.prompt_per_token_usd,
                pricing.completion_per_token_usd,
                pricing.per_request_usd,
                pricing.per_image_usd,
            )
        )
        token_usage_available = (
            pricing.prompt_per_token_usd is None or isinstance(prompt_tokens, int)
        ) and (
            pricing.completion_per_token_usd is None
            or isinstance(completion_tokens, int)
        )
        if specified and token_usage_available:
            cost = (pricing.per_request_usd or 0) + image_count * (
                pricing.per_image_usd or 0
            )
            if pricing.prompt_per_token_usd is not None and isinstance(
                prompt_tokens, int
            ):
                cost += prompt_tokens * pricing.prompt_per_token_usd
            if pricing.completion_per_token_usd is not None and isinstance(
                completion_tokens, int
            ):
                cost += completion_tokens * pricing.completion_per_token_usd
            source = CostSource.ESTIMATED
    return Usage(
        prompt_tokens=(
            raw.get("prompt_tokens") if isinstance(raw.get("prompt_tokens"), int) else None
        ),
        completion_tokens=(
            raw.get("completion_tokens") if isinstance(raw.get("completion_tokens"), int) else None
        ),
        total_tokens=raw.get("total_tokens") if isinstance(raw.get("total_tokens"), int) else None,
        cost_usd=float(cost) if isinstance(cost, (int, float)) else None,
        cost_source=source,
    )


class OpenAICompatibleAdapter:
    """非流式视觉 Chat Completions Adapter。"""

    def __init__(self, *, client: httpx.AsyncClient | None = None) -> None:
        self._client = client

    @property
    def kind(self) -> AdapterKind:
        return AdapterKind.OPENAI_COMPATIBLE

    def _base_url(self, candidate: CandidateSpec) -> str:
        if candidate.base_url is None:
            raise ProviderConfigurationError("base_url_missing", "OpenAI-compatible 缺少 base_url")
        if candidate.base_url.username or candidate.base_url.password:
            raise ProviderConfigurationError(
                "base_url_credentials_forbidden", "base_url 不允许内嵌账号或密钥"
            )
        return str(candidate.base_url)

    def _requires_base_url(self) -> bool:
        return True

    def _headers(self, candidate: CandidateSpec) -> dict[str, str]:
        return {
            "Authorization": f"Bearer {_api_key(candidate)}",
            "Content-Type": "application/json",
        }

    def _provider_payload(self, candidate: CandidateSpec) -> dict[str, Any] | None:
        return None

    def _request_headers(self, candidate: CandidateSpec) -> dict[str, str]:
        return self._headers(candidate)

    def _metadata(self, payload: dict[str, Any], response: httpx.Response) -> dict[str, Any]:
        return {}

    def _provider_name(self, payload: dict[str, Any]) -> str | None:
        provider = payload.get("provider")
        return str(provider) if provider is not None else None

    async def discover(self, candidate: CandidateSpec) -> list[ModelCapability]:
        client, owned = self._client or httpx.AsyncClient(), self._client is None
        try:
            response = await client.get(
                _models_endpoint(self._base_url(candidate)),
                headers=self._request_headers(candidate),
                timeout=candidate.timeout_seconds,
            )
            response.raise_for_status()
            try:
                payload = response.json()
            except (json.JSONDecodeError, ValueError) as exc:
                raise ProviderRequestError(
                    "model_discovery_failed", "Provider 模型列表不是有效 JSON"
                ) from exc
            records = payload.get("data", []) if isinstance(payload, dict) else []
            return [
                ModelCapability(
                    model=str(item["id"]),
                    supported_parameters=tuple(
                        sorted(str(value) for value in item.get("supported_parameters", []))
                    ),
                    input_modalities=tuple(
                        sorted(
                            str(value)
                            for value in (
                                item.get("architecture", {}).get("input_modalities", [])
                                if isinstance(item.get("architecture"), dict)
                                else []
                            )
                        )
                    ),
                )
                for item in records
                if isinstance(item, dict) and item.get("id")
            ]
        except httpx.RequestError as exc:
            raise ProviderRequestError(
                "model_discovery_failed", "无法获取 Provider 模型列表"
            ) from exc
        except httpx.HTTPStatusError as exc:
            raise ProviderRequestError(
                "model_discovery_failed",
                f"Provider 模型列表返回 HTTP {exc.response.status_code}",
                status_code=exc.response.status_code,
            ) from exc
        finally:
            if owned:
                await client.aclose()

    async def validate(
        self, candidate: CandidateSpec, schema: dict[str, Any]
    ) -> AdapterValidation:
        errors: list[str] = []
        if candidate.adapter is not self.kind:
            errors.append("adapter_kind_mismatch")
        if self._requires_base_url() and candidate.base_url is None:
            errors.append("base_url_missing")
        elif candidate.base_url is not None and (
            candidate.base_url.username or candidate.base_url.password
        ):
            errors.append("base_url_credentials_forbidden")
        if candidate.api_key_env is None or not os.getenv(candidate.api_key_env):
            errors.append("api_key_missing")
        reserved = sorted(_RESERVED_PARAMETERS & set(candidate.parameters))
        errors.extend(f"reserved_parameter:{name}" for name in reserved)
        warnings = [
            f"schema_keyword_requires_provider_verification:{issue.path}:{issue.keyword}"
            for issue in inspect_schema_compatibility(schema)
        ]
        mode = (
            "prompt"
            if candidate.structured_output is StructuredOutputStrategy.PROMPT_ONLY
            else "native"
        )
        if not errors:
            try:
                capabilities = await self.discover(candidate)
            except ProviderRequestError as exc:
                errors.append(f"model_capability_discovery_failed:{exc.code}")
            else:
                capability = next(
                    (item for item in capabilities if item.model == candidate.model), None
                )
                if capability is None:
                    errors.append("model_not_found")
                else:
                    capability_validation = validate_model_capability(candidate, capability)
                    errors.extend(capability_validation.errors)
                    warnings.extend(capability_validation.warnings)
        return AdapterValidation(
            valid=not errors,
            errors=tuple(errors),
            warnings=tuple(warnings),
            effective_structured_output_mode=mode,
        )

    def _body(self, request: ProviderRequest, *, force_prompt: bool = False) -> dict[str, Any]:
        candidate = request.candidate
        reserved = _RESERVED_PARAMETERS & set(candidate.parameters)
        if reserved:
            raise ProviderConfigurationError(
                "reserved_parameter", f"候选参数覆盖了保留字段: {', '.join(sorted(reserved))}"
            )
        prompt = request.prompt
        if request.variables:
            prompt += f"\n\n输入变量：\n{canonical_json(request.variables)}"
        use_native = (
            candidate.structured_output is not StructuredOutputStrategy.PROMPT_ONLY
            and not force_prompt
        )
        if not use_native:
            prompt += (
                "\n\n只输出一个符合以下 JSON Schema 的 JSON 对象，不要输出 Markdown：\n"
                + canonical_json(request.schema)
            )
        content: list[dict[str, Any]] = [{"type": "text", "text": prompt}]
        for image, media_type in zip(
            request.images, request.image_media_types, strict=True
        ):
            encoded = base64.b64encode(image).decode("ascii")
            content.append(
                {
                    "type": "image_url",
                    "image_url": {"url": f"data:{media_type};base64,{encoded}"},
                }
            )
        body: dict[str, Any] = {
            "model": candidate.model,
            "messages": [{"role": "user", "content": content}],
            "stream": False,
            **candidate.parameters,
        }
        if use_native:
            body["response_format"] = {
                "type": "json_schema",
                "json_schema": {
                    "name": "vlmforge_output",
                    "strict": True,
                    "schema": request.schema,
                },
            }
        provider = self._provider_payload(candidate)
        if provider is not None:
            body["provider"] = provider
        return body

    async def _post_with_retry(
        self,
        client: httpx.AsyncClient,
        candidate: CandidateSpec,
        body: dict[str, Any],
    ) -> tuple[httpx.Response, int]:
        for index in range(_MAX_ATTEMPTS):
            try:
                response = await client.post(
                    _endpoint(self._base_url(candidate)),
                    headers=self._request_headers(candidate),
                    json=body,
                    timeout=candidate.timeout_seconds,
                )
            except httpx.RequestError as exc:
                raise ProviderUncertainError(
                    "provider_request_uncertain",
                    "网络在 Provider 调用期间中断，无法确认是否已经执行或扣费",
                ) from exc
            if response.status_code not in _RETRYABLE_STATUS:
                return response, index
            if index + 1 < _MAX_ATTEMPTS:
                await asyncio.sleep(_retry_after(response))
        raise ProviderRetryExhaustedError(
            "provider_retry_exhausted",
            f"Provider 在 {_MAX_ATTEMPTS} 次请求后仍返回 {response.status_code}",
            status_code=response.status_code,
        )

    async def invoke(self, request: ProviderRequest) -> ProviderResponse:
        candidate = request.candidate
        if candidate.adapter is not self.kind:
            raise ProviderConfigurationError("adapter_kind_mismatch", "候选 Adapter 类型不匹配")
        client, owned = self._client or httpx.AsyncClient(), self._client is None
        started = time.perf_counter()
        force_prompt = False
        fallback_used = False
        retry_count = 0
        try:
            response, retry_count = await self._post_with_retry(
                client, candidate, self._body(request)
            )
            if (
                response.status_code == 400
                and candidate.structured_output is StructuredOutputStrategy.NATIVE_PREFERRED
                and any(
                    marker in _safe_error(response).lower()
                    for marker in ("response_format", "json_schema", "structured output")
                )
            ):
                force_prompt = True
                fallback_used = True
                response, extra_retries = await self._post_with_retry(
                    client, candidate, self._body(request, force_prompt=True)
                )
                retry_count += extra_retries + 1
            if response.status_code >= 400:
                raise ProviderRequestError(
                    "provider_http_error",
                    _safe_error(response),
                    status_code=response.status_code,
                )
            try:
                payload = response.json()
            except (json.JSONDecodeError, ValueError) as exc:
                raise ProviderRequestError(
                    "invalid_provider_response", "Provider 返回的响应不是 JSON"
                ) from exc
            if not isinstance(payload, dict):
                raise ProviderRequestError(
                    "invalid_provider_response", "Provider 响应顶层不是对象"
                )
            metadata = self._metadata(payload, response)
            if fallback_used:
                metadata["structured_output_fallback"] = {
                    "from": "native",
                    "to": "prompt",
                    "reason": "provider_explicitly_rejected_native_schema",
                }
            return ProviderResponse(
                raw_text=_extract_content(payload),
                usage=_usage(payload, candidate, image_count=len(request.images)),
                provider_request_id=(
                    str(payload.get("id"))
                    if payload.get("id") is not None
                    else response.headers.get("X-Request-ID")
                ),
                provider_name=self._provider_name(payload),
                latency_ms=(time.perf_counter() - started) * 1000,
                retry_count=retry_count,
                structured_output_mode="prompt" if force_prompt else "native",
                metadata=metadata,
            )
        finally:
            if owned:
                await client.aclose()


__all__ = ["OpenAICompatibleAdapter"]
