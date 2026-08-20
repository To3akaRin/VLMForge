from __future__ import annotations

import json

import httpx
import pytest

from vlmforge.domain.models import AdapterKind, CandidateSpec, StructuredOutputStrategy
from vlmforge.providers import (
    ModelCapability,
    OpenAICompatibleAdapter,
    OpenRouterAdapter,
    ProviderConfigurationError,
    ProviderRequest,
    ProviderRetryExhaustedError,
    ProviderUncertainError,
    ReplayAdapter,
    validate_model_capability,
)


def _candidate(adapter: AdapterKind, **overrides: object) -> CandidateSpec:
    values: dict[str, object] = {
        "id": "candidate-1",
        "name": "Candidate",
        "adapter": adapter,
        "model": "vendor/model",
        "api_key_env": "TEST_PROVIDER_KEY",
        "timeout_seconds": 10,
    }
    values.update(overrides)
    return CandidateSpec.model_validate(values)


def _request(candidate: CandidateSpec) -> ProviderRequest:
    return ProviderRequest(
        candidate=candidate,
        prompt="提取属性",
        schema={
            "type": "object",
            "properties": {"category": {"type": "string"}},
            "required": ["category"],
            "additionalProperties": False,
        },
        images=[b"png-bytes"],
        image_media_types=["image/png"],
        request_id="req-1",
    )


@pytest.mark.asyncio
async def test_replay_adapter_is_deterministic() -> None:
    candidate = _candidate(AdapterKind.REPLAY, api_key_env=None)
    adapter = ReplayAdapter(
        {
            "candidate-1": [
                {
                    "content": {"category": "shirt"},
                    "usage": {"prompt_tokens": 5, "completion_tokens": 2, "cost_usd": 0},
                }
            ]
        }
    )

    response = await adapter.invoke(_request(candidate))

    assert json.loads(response.raw_text) == {"category": "shirt"}
    assert response.provider_name == "replay"
    assert response.usage.cost_usd == 0


@pytest.mark.asyncio
async def test_openrouter_sends_privacy_routing_metadata_and_cache_headers(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("TEST_PROVIDER_KEY", "secret-token")
    captured: dict[str, object] = {}

    def handler(request: httpx.Request) -> httpx.Response:
        captured["headers"] = dict(request.headers)
        captured["body"] = json.loads(request.content)
        return httpx.Response(
            200,
            json={
                "id": "gen-1",
                "provider": "OpenAI",
                "choices": [{"message": {"content": "{\"category\":\"shirt\"}"}}],
                "usage": {
                    "prompt_tokens": 10,
                    "completion_tokens": 4,
                    "total_tokens": 14,
                    "cost": 0.002,
                },
                "openrouter_metadata": {"attempt": 1},
            },
        )

    client = httpx.AsyncClient(transport=httpx.MockTransport(handler))
    candidate = _candidate(
        AdapterKind.OPENROUTER,
        provider_order=["openai"],
        structured_output=StructuredOutputStrategy.NATIVE_ONLY,
    )
    adapter = OpenRouterAdapter(client=client)

    response = await adapter.invoke(_request(candidate))
    await client.aclose()

    body = captured["body"]
    headers = captured["headers"]
    assert isinstance(body, dict)
    assert isinstance(headers, dict)
    assert body["provider"] == {
        "order": ["openai"],
        "allow_fallbacks": False,
        "require_parameters": True,
        "data_collection": "deny",
    }
    assert body["response_format"]["json_schema"]["strict"] is True
    assert headers["x-openrouter-cache"] == "false"
    assert headers["x-openrouter-metadata"] == "enabled"
    assert response.usage.cost_usd == 0.002
    assert response.metadata["openrouter_metadata"] == {"attempt": 1}
    assert "secret-token" not in repr(response)


@pytest.mark.asyncio
async def test_openai_compatible_retries_only_explicit_429_or_503(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("TEST_PROVIDER_KEY", "secret-token")
    attempts = 0

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal attempts
        attempts += 1
        if attempts < 3:
            return httpx.Response(503, headers={"Retry-After": "0"}, json={"error": "busy"})
        return httpx.Response(
            200,
            json={
                "id": "ok",
                "choices": [{"message": {"content": "{\"category\":\"shirt\"}"}}],
                "usage": {"prompt_tokens": 1, "completion_tokens": 1, "total_tokens": 2},
            },
        )

    client = httpx.AsyncClient(transport=httpx.MockTransport(handler))
    candidate = _candidate(
        AdapterKind.OPENAI_COMPATIBLE,
        base_url="https://example.test/v1",
        structured_output=StructuredOutputStrategy.PROMPT_ONLY,
    )
    response = await OpenAICompatibleAdapter(client=client).invoke(_request(candidate))
    await client.aclose()

    assert attempts == 3
    assert response.retry_count == 2


@pytest.mark.asyncio
async def test_network_failure_is_uncertain_and_not_retried(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("TEST_PROVIDER_KEY", "secret-token")
    attempts = 0

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal attempts
        attempts += 1
        raise httpx.ReadError("connection lost", request=request)

    client = httpx.AsyncClient(transport=httpx.MockTransport(handler))
    candidate = _candidate(
        AdapterKind.OPENAI_COMPATIBLE,
        base_url="https://example.test/v1",
    )

    with pytest.raises(ProviderUncertainError):
        await OpenAICompatibleAdapter(client=client).invoke(_request(candidate))
    await client.aclose()
    assert attempts == 1


@pytest.mark.asyncio
async def test_openrouter_preflight_requires_fixed_provider_and_reports_schema_keyword(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("TEST_PROVIDER_KEY", "secret-token")
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            json={
                "data": [
                    {
                        "id": "vendor/model",
                        "supported_parameters": ["response_format"],
                        "architecture": {"input_modalities": ["image", "text"]},
                    }
                ]
            },
        )

    client = httpx.AsyncClient(transport=httpx.MockTransport(handler))
    candidate = _candidate(AdapterKind.OPENROUTER, provider_order=[])

    result = await OpenRouterAdapter(client=client).validate(
        candidate, {"type": "object", "unevaluatedProperties": False}
    )
    await client.aclose()

    assert result.valid is False
    assert "openrouter_provider_order_required" in result.errors
    assert any("unevaluatedProperties" in warning for warning in result.warnings)


def test_discovered_model_capabilities_reject_ignored_parameters() -> None:
    candidate = _candidate(
        AdapterKind.OPENROUTER,
        parameters={"temperature": 0, "seed": 42},
        structured_output=StructuredOutputStrategy.NATIVE_ONLY,
    )
    capability = ModelCapability(
        model="vendor/model",
        supported_parameters=("temperature", "response_format"),
        input_modalities=("text", "image"),
    )

    result = validate_model_capability(candidate, capability)

    assert result.valid is False
    assert "unsupported_parameter:seed" in result.errors


def test_provider_request_rejects_invalid_image_contract() -> None:
    candidate = _candidate(AdapterKind.REPLAY, api_key_env=None)
    with pytest.raises(ValueError, match="数量"):
        ProviderRequest(
            candidate=candidate,
            prompt="prompt",
            schema={},
            images=[b"one"],
            image_media_types=[],
            request_id="request",
        )

    with pytest.raises(ValueError, match="media type"):
        ProviderRequest(
            candidate=candidate,
            prompt="prompt",
            schema={},
            images=[b"one"],
            image_media_types=["text/plain"],
            request_id="request",
        )


@pytest.mark.asyncio
async def test_prompt_only_uses_base64_and_pricing_override(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("TEST_PROVIDER_KEY", "secret-token")
    captured: dict[str, object] = {}

    def handler(request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content)
        captured["body"] = body
        return httpx.Response(
            200,
            json={
                "id": "ok",
                "choices": [{"message": {"content": "{\"category\":\"shirt\"}"}}],
                "usage": {"prompt_tokens": 10, "completion_tokens": 5, "total_tokens": 15},
            },
        )

    client = httpx.AsyncClient(transport=httpx.MockTransport(handler))
    candidate = _candidate(
        AdapterKind.OPENAI_COMPATIBLE,
        base_url="https://example.test/v1",
        structured_output=StructuredOutputStrategy.PROMPT_ONLY,
        pricing_override={
            "prompt_per_token_usd": 0.001,
            "completion_per_token_usd": 0.002,
            "per_request_usd": 0.01,
            "per_image_usd": 0.02,
        },
    )

    response = await OpenAICompatibleAdapter(client=client).invoke(_request(candidate))
    await client.aclose()

    body = captured["body"]
    assert isinstance(body, dict)
    assert "response_format" not in body
    content = body["messages"][0]["content"]
    assert content[1]["image_url"]["url"].startswith("data:image/png;base64,")
    assert response.usage.cost_usd == pytest.approx(0.05)
    assert response.usage.cost_source.value == "estimated"


@pytest.mark.asyncio
async def test_flat_pricing_override_does_not_require_token_usage(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("TEST_PROVIDER_KEY", "secret-token")

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            json={
                "id": "ok",
                "choices": [{"message": {"content": "{\"category\":\"shirt\"}"}}],
            },
        )

    client = httpx.AsyncClient(transport=httpx.MockTransport(handler))
    candidate = _candidate(
        AdapterKind.OPENAI_COMPATIBLE,
        base_url="https://example.test/v1",
        pricing_override={"per_request_usd": 0.01, "per_image_usd": 0.02},
    )

    response = await OpenAICompatibleAdapter(client=client).invoke(_request(candidate))
    await client.aclose()

    assert response.usage.cost_usd == pytest.approx(0.03)
    assert response.usage.cost_source.value == "estimated"


@pytest.mark.asyncio
async def test_native_preferred_fallback_is_explicit_in_metadata(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("TEST_PROVIDER_KEY", "secret-token")
    bodies: list[dict[str, object]] = []

    def handler(request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content)
        bodies.append(body)
        if len(bodies) == 1:
            return httpx.Response(
                400,
                json={"error": {"message": "response_format json_schema unsupported"}},
            )
        return httpx.Response(
            200,
            json={
                "id": "ok",
                "choices": [{"message": {"content": "{\"category\":\"shirt\"}"}}],
            },
        )

    client = httpx.AsyncClient(transport=httpx.MockTransport(handler))
    candidate = _candidate(
        AdapterKind.OPENAI_COMPATIBLE,
        base_url="https://example.test/v1",
        structured_output=StructuredOutputStrategy.NATIVE_PREFERRED,
    )

    response = await OpenAICompatibleAdapter(client=client).invoke(_request(candidate))
    await client.aclose()

    assert "response_format" in bodies[0]
    assert "response_format" not in bodies[1]
    assert response.structured_output_mode == "prompt"
    assert response.metadata["structured_output_fallback"]["to"] == "prompt"
    assert response.retry_count == 1


@pytest.mark.asyncio
async def test_retry_exhaustion_is_failed_not_uncertain(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("TEST_PROVIDER_KEY", "secret-token")
    attempts = 0

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal attempts
        attempts += 1
        return httpx.Response(429, headers={"Retry-After": "0"})

    client = httpx.AsyncClient(transport=httpx.MockTransport(handler))
    candidate = _candidate(
        AdapterKind.OPENAI_COMPATIBLE,
        base_url="https://example.test/v1",
    )
    with pytest.raises(ProviderRetryExhaustedError):
        await OpenAICompatibleAdapter(client=client).invoke(_request(candidate))
    await client.aclose()
    assert attempts == 3


@pytest.mark.asyncio
async def test_discover_reads_reported_parameters_and_image_modality(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("TEST_PROVIDER_KEY", "secret-token")

    def handler(request: httpx.Request) -> httpx.Response:
        assert request.url.path == "/v1/models"
        return httpx.Response(
            200,
            json={
                "data": [
                    {
                        "id": "vendor/model",
                        "supported_parameters": ["temperature", "response_format"],
                        "architecture": {"input_modalities": ["text", "image"]},
                    }
                ]
            },
        )

    client = httpx.AsyncClient(transport=httpx.MockTransport(handler))
    candidate = _candidate(
        AdapterKind.OPENAI_COMPATIBLE,
        base_url="https://example.test/v1",
    )

    capabilities = await OpenAICompatibleAdapter(client=client).discover(candidate)
    await client.aclose()

    assert capabilities[0].supported_parameters == ("response_format", "temperature")
    assert capabilities[0].input_modalities == ("image", "text")


@pytest.mark.asyncio
async def test_openai_compatible_preflight_rejects_provider_ignored_parameter(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("TEST_PROVIDER_KEY", "secret-token")

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            json={
                "data": [
                    {
                        "id": "vendor/model",
                        "supported_parameters": ["response_format"],
                        "architecture": {"input_modalities": ["image", "text"]},
                    }
                ]
            },
        )

    client = httpx.AsyncClient(transport=httpx.MockTransport(handler))
    candidate = _candidate(
        AdapterKind.OPENAI_COMPATIBLE,
        base_url="https://example.test/v1",
        parameters={"seed": 42},
    )

    result = await OpenAICompatibleAdapter(client=client).validate(candidate, {"type": "object"})
    await client.aclose()

    assert result.valid is False
    assert "unsupported_parameter:seed" in result.errors


@pytest.mark.asyncio
async def test_replay_missing_index_is_configuration_error() -> None:
    candidate = _candidate(AdapterKind.REPLAY, api_key_env=None)
    adapter = ReplayAdapter({"candidate-1": [{"content": {"ok": True}}]})
    request = _request(candidate)
    missing = ProviderRequest(
        candidate=request.candidate,
        prompt=request.prompt,
        schema=request.schema,
        images=request.images,
        image_media_types=request.image_media_types,
        request_id=request.request_id,
        replay_index=1,
    )

    with pytest.raises(ProviderConfigurationError, match="响应序号"):
        await adapter.invoke(missing)
