"""Provider Adapter 稳定协议与不会泄露密钥的结果类型。"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Protocol

from vlmforge.domain.models import (
    AdapterKind,
    CandidateSpec,
    StructuredOutputStrategy,
    Usage,
)


@dataclass(frozen=True, slots=True)
class ProviderRequest:
    candidate: CandidateSpec
    prompt: str
    schema: dict[str, Any]
    images: list[bytes]
    image_media_types: list[str]
    request_id: str
    variables: dict[str, Any] = field(default_factory=dict)
    replay_index: int = 0

    def __post_init__(self) -> None:
        if not self.prompt.strip():
            raise ValueError("Provider prompt 不允许为空")
        if len(self.images) != len(self.image_media_types):
            raise ValueError("images 与 image_media_types 数量必须一致")
        if not self.images:
            raise ValueError("视觉模型请求至少需要一张图片")
        if len(self.images) > 16:
            raise ValueError("视觉模型请求最多允许 16 张图片")
        allowed_media_types = {"image/png", "image/jpeg", "image/webp"}
        if any(media_type not in allowed_media_types for media_type in self.image_media_types):
            raise ValueError("图片 media type 只允许 PNG、JPEG 或 WebP")
        if any(len(image) > 32 * 1024 * 1024 for image in self.images):
            raise ValueError("单张图片不允许超过 32 MiB")
        if sum(len(image) for image in self.images) > 64 * 1024 * 1024:
            raise ValueError("图片总大小不允许超过 64 MiB")


@dataclass(frozen=True, slots=True)
class ProviderResponse:
    raw_text: str
    usage: Usage
    provider_request_id: str | None = None
    provider_name: str | None = None
    latency_ms: float | None = None
    retry_count: int = 0
    structured_output_mode: str = "prompt"
    metadata: dict[str, Any] = field(default_factory=dict)


@dataclass(frozen=True, slots=True)
class AdapterValidation:
    valid: bool
    errors: tuple[str, ...] = ()
    warnings: tuple[str, ...] = ()
    effective_structured_output_mode: str = "prompt"


@dataclass(frozen=True, slots=True)
class ModelCapability:
    model: str
    supported_parameters: tuple[str, ...] = ()
    input_modalities: tuple[str, ...] = ()
    provider_name: str | None = None


def validate_model_capability(
    candidate: CandidateSpec, capability: ModelCapability
) -> AdapterValidation:
    """把冻结的候选参数与发现到的模型能力逐项对比，禁止静默忽略。"""

    errors: list[str] = []
    warnings: list[str] = []
    if capability.model != candidate.model:
        errors.append("model_capability_mismatch")
    supported = set(capability.supported_parameters)
    if supported:
        errors.extend(
            f"unsupported_parameter:{parameter}"
            for parameter in sorted(set(candidate.parameters) - supported)
        )
        if (
            candidate.structured_output is not StructuredOutputStrategy.PROMPT_ONLY
            and not {"response_format", "structured_outputs"} & supported
        ):
            errors.append("native_structured_output_unsupported")
    elif candidate.parameters or (
        candidate.structured_output is not StructuredOutputStrategy.PROMPT_ONLY
    ):
        warnings.append("provider_does_not_report_parameter_capabilities")
    if capability.input_modalities and "image" not in capability.input_modalities:
        errors.append("image_input_unsupported")
    mode = (
        "prompt"
        if candidate.structured_output is StructuredOutputStrategy.PROMPT_ONLY
        else "native"
    )
    return AdapterValidation(
        valid=not errors,
        errors=tuple(errors),
        warnings=tuple(warnings),
        effective_structured_output_mode=mode,
    )


class ProviderAdapter(Protocol):
    """模型 Provider 的发现、预检与调用扩展协议。"""

    @property
    def kind(self) -> AdapterKind: ...

    async def discover(self, candidate: CandidateSpec) -> list[ModelCapability]: ...

    async def validate(
        self, candidate: CandidateSpec, schema: dict[str, Any]
    ) -> AdapterValidation: ...

    async def invoke(self, request: ProviderRequest) -> ProviderResponse: ...


class ProviderError(RuntimeError):
    """可安全展示的 Provider 基础异常。"""

    def __init__(self, code: str, message: str, *, status_code: int | None = None) -> None:
        super().__init__(message)
        self.code = code
        self.status_code = status_code


class ProviderConfigurationError(ProviderError):
    pass


class ProviderRequestError(ProviderError):
    pass


class ProviderRetryExhaustedError(ProviderError):
    pass


class ProviderUncertainError(ProviderError):
    """请求可能已经到达付费 Provider，禁止自动重试。"""


__all__ = [
    "AdapterValidation",
    "ModelCapability",
    "ProviderAdapter",
    "ProviderConfigurationError",
    "ProviderError",
    "ProviderRequest",
    "ProviderRequestError",
    "ProviderResponse",
    "ProviderRetryExhaustedError",
    "ProviderUncertainError",
    "validate_model_capability",
]
