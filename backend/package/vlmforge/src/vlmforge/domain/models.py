"""VLMForge 跨 CLI、API、Worker 与评测内核共享的稳定类型。"""

from __future__ import annotations

import operator
from datetime import datetime
from enum import StrEnum
from typing import Annotated, Any, Literal, TypedDict

from pydantic import BaseModel, ConfigDict, Field, HttpUrl, model_validator


class StrictModel(BaseModel):
    """拒绝未知字段，防止评测配置被静默忽略。"""

    model_config = ConfigDict(extra="forbid")


class AdapterKind(StrEnum):
    OPENROUTER = "openrouter"
    OPENAI_COMPATIBLE = "openai_compatible"
    REPLAY = "replay"


class StructuredOutputStrategy(StrEnum):
    NATIVE_ONLY = "native_only"
    NATIVE_PREFERRED = "native_preferred"
    PROMPT_ONLY = "prompt_only"


class RuleSeverity(StrEnum):
    CRITICAL = "critical"
    WARNING = "warning"


class AttemptStatus(StrEnum):
    PLANNED = "planned"
    RUNNING = "running"
    SUCCEEDED = "succeeded"
    FAILED = "failed"
    UNCERTAIN = "uncertain"
    CANCELLED = "cancelled"


class RunStatus(StrEnum):
    DRAFT = "draft"
    QUEUED = "queued"
    PREFLIGHT = "preflight"
    RUNNING = "running"
    WAITING_REVIEW = "waiting_review"
    AGGREGATING = "aggregating"
    COMPLETED = "completed"
    PARTIAL = "partial"
    FAILED = "failed"
    CANCELLED = "cancelled"


class CostSource(StrEnum):
    ACTUAL = "actual"
    ESTIMATED = "estimated"
    UNKNOWN = "unknown"


class DecisionObjective(StrEnum):
    COST = "cost"
    LATENCY = "latency"
    QUALITY = "quality"


class DatasetManifest(StrictModel):
    schema_version: Literal[1] = 1
    name: str = Field(min_length=1, max_length=120)
    version: str = Field(min_length=1, max_length=40)
    description: str = Field(default="", max_length=2000)
    prompt_path: str
    schema_path: str
    rules_path: str | None = None
    cases_path: str = "cases.jsonl"
    image_preprocessing_version: str = "v1"


class DatasetCase(StrictModel):
    case_id: str = Field(min_length=1, max_length=160)
    images: list[str] = Field(min_length=1, max_length=16)
    variables: dict[str, Any] = Field(default_factory=dict)
    expected: dict[str, Any] | None = None
    tags: list[str] = Field(default_factory=list)


class BusinessRule(StrictModel):
    id: str = Field(min_length=1, max_length=120)
    severity: RuleSeverity = RuleSeverity.CRITICAL
    description: str = Field(min_length=1, max_length=1000)
    logic: dict[str, Any]


class PricingOverride(StrictModel):
    prompt_per_token_usd: float | None = Field(default=None, ge=0)
    completion_per_token_usd: float | None = Field(default=None, ge=0)
    per_request_usd: float | None = Field(default=None, ge=0)
    per_image_usd: float | None = Field(default=None, ge=0)


class CandidateSpec(StrictModel):
    id: str = Field(min_length=1, max_length=120)
    name: str = Field(min_length=1, max_length=160)
    adapter: AdapterKind
    model: str = Field(min_length=1, max_length=240)
    base_url: HttpUrl | None = None
    api_key_env: str | None = Field(default=None, pattern=r"^[A-Z][A-Z0-9_]*$")
    provider_order: list[str] = Field(default_factory=list)
    parameters: dict[str, Any] = Field(default_factory=dict)
    structured_output: StructuredOutputStrategy = StructuredOutputStrategy.NATIVE_PREFERRED
    data_collection: Literal["allow", "deny"] = "deny"
    disable_cache: bool = True
    allow_fallbacks: bool = False
    timeout_seconds: float = Field(default=60, gt=0, le=600)
    concurrency: int = Field(default=2, ge=1, le=32)
    pricing_override: PricingOverride | None = None

    @model_validator(mode="after")
    def validate_adapter_configuration(self) -> CandidateSpec:
        if self.adapter is AdapterKind.OPENAI_COMPATIBLE and self.base_url is None:
            raise ValueError("OpenAI-compatible candidate requires base_url")
        if self.adapter is AdapterKind.REPLAY and self.api_key_env is not None:
            raise ValueError("Replay candidate must not reference an API key")
        return self


class ExperimentProtocol(StrictModel):
    repeats_per_case: int = Field(default=3, ge=1, le=20)
    warmup_requests_per_candidate: int = Field(default=1, ge=0, le=10)
    concurrency_per_candidate: int = Field(default=2, ge=1, le=32)
    random_seed: int = 42


class DecisionGates(StrictModel):
    min_schema_pass_rate: float | None = Field(default=None, ge=0, le=1)
    min_critical_rule_pass_rate: float | None = Field(default=None, ge=0, le=1)
    min_coverage: float | None = Field(default=None, ge=0, le=1)
    max_p95_latency_ms: float | None = Field(default=None, gt=0)
    max_cost_per_success_usd: float | None = Field(default=None, ge=0)


class DecisionSpec(StrictModel):
    gates: DecisionGates
    objective: DecisionObjective
    tie_breakers: list[DecisionObjective] = Field(
        default_factory=lambda: [DecisionObjective.LATENCY]
    )


class ExperimentSpec(StrictModel):
    schema_version: Literal[1] = 1
    name: str = Field(min_length=1, max_length=160)
    dataset_id: str = Field(min_length=1, max_length=120)
    candidates: list[CandidateSpec] = Field(min_length=1, max_length=32)
    protocol: ExperimentProtocol = Field(default_factory=ExperimentProtocol)
    decision: DecisionSpec
    human_review: bool = False

    @model_validator(mode="after")
    def validate_concurrency_contract(self) -> ExperimentSpec:
        mismatched = [
            candidate.id
            for candidate in self.candidates
            if candidate.concurrency != self.protocol.concurrency_per_candidate
        ]
        if mismatched:
            raise ValueError(
                "protocol.concurrency_per_candidate 必须与每个 CandidateSpec.concurrency "
                f"一致；冲突候选: {', '.join(mismatched)}"
            )
        return self


class Usage(StrictModel):
    prompt_tokens: int | None = Field(default=None, ge=0)
    completion_tokens: int | None = Field(default=None, ge=0)
    total_tokens: int | None = Field(default=None, ge=0)
    cost_usd: float | None = Field(default=None, ge=0)
    cost_source: CostSource = CostSource.UNKNOWN


class AttemptResult(StrictModel):
    attempt_id: str
    run_id: str
    case_id: str
    candidate_id: str
    repeat_index: int = Field(ge=0)
    warmup: bool = False
    status: AttemptStatus
    latency_ms: float | None = Field(default=None, ge=0)
    ttft_ms: float | None = Field(default=None, ge=0)
    provider_request_id: str | None = None
    provider_name: str | None = None
    parsed_output: dict[str, Any] | None = None
    raw_artifact_id: str | None = None
    usage: Usage = Field(default_factory=Usage)
    retry_count: int = Field(default=0, ge=0)
    error_type: str | None = None
    error_summary: str | None = None


class EvaluationResult(StrictModel):
    evaluator: str
    score: float | None = Field(default=None, ge=0, le=1)
    passed: bool | None = None
    severity: RuleSeverity | None = None
    details: dict[str, Any] = Field(default_factory=dict)


class CandidateMetrics(StrictModel):
    candidate_id: str
    quality: float = Field(ge=0, le=1)
    quality_ci_low: float = Field(ge=0, le=1)
    quality_ci_high: float = Field(ge=0, le=1)
    schema_pass_rate: float = Field(ge=0, le=1)
    critical_rule_pass_rate: float = Field(ge=0, le=1)
    coverage: float = Field(ge=0, le=1)
    p50_latency_ms: float | None = Field(default=None, ge=0)
    p95_latency_ms: float | None = Field(default=None, ge=0)
    cost_per_success_usd: float | None = Field(default=None, ge=0)
    cost_source: CostSource
    eligible: bool
    pareto: bool = False
    rejection_reasons: list[str] = Field(default_factory=list)


class DecisionReport(StrictModel):
    run_id: str
    generated_at: datetime
    candidates: list[CandidateMetrics]
    recommended_candidate_id: str | None = None
    recommendation_reason: str | None = None
    report_digest: str


class RunEvent(StrictModel):
    event_id: str
    run_id: str
    sequence: int = Field(ge=1)
    event_type: str
    status: RunStatus
    node: str | None = None
    candidate_id: str | None = None
    case_id: str | None = None
    progress_completed: int | None = Field(default=None, ge=0)
    progress_total: int | None = Field(default=None, ge=0)
    timestamp: datetime
    payload: dict[str, Any] = Field(default_factory=dict)


def merge_equal_run_id(left: str, right: str) -> str:
    """LangGraph 并行分支只能合并同一运行的 ID。"""

    if not left:
        return right
    if not right:
        return left
    if left != right:
        raise ValueError("并行分支的 run_id 不一致")
    return left


class RunGraphState(TypedDict, total=False):
    """公开的轻量运行图契约；禁止图片、原文与报告正文进入检查点。"""

    run_id: Annotated[str, merge_equal_run_id]
    status: str
    human_review: bool
    attempt_ids: list[str]
    warmup_attempt_ids: list[str]
    scored_attempt_ids: list[str]
    completed_attempt_ids: Annotated[list[str], operator.add]
    progress_completed: int
    progress_total: int
    candidate_metrics: list[dict[str, Any]]
    gated_metrics: list[dict[str, Any]]
    decision_report: dict[str, Any]
    report_id: str
    review_id: str
