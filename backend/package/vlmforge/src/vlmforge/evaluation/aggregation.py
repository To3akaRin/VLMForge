"""把正式 Attempt 汇总为决策层候选指标。"""

from __future__ import annotations

import math
from dataclasses import dataclass

from vlmforge.domain.models import AttemptStatus, CandidateMetrics, CostSource
from vlmforge.evaluation.core import bootstrap_mean_ci


@dataclass(frozen=True, slots=True)
class AttemptScore:
    """决策汇总所需的最小 Attempt 投影。"""

    status: AttemptStatus
    quality: float | None
    schema_passed: bool
    critical_rules_passed: bool
    latency_ms: float | None
    cost_usd: float | None
    cost_source: CostSource
    warmup: bool = False

    def __post_init__(self) -> None:
        if self.quality is not None and not 0 <= self.quality <= 1:
            raise ValueError("quality 必须位于 0 与 1 之间")
        if self.latency_ms is not None and self.latency_ms < 0:
            raise ValueError("latency_ms 不允许为负数")
        if self.cost_usd is not None and self.cost_usd < 0:
            raise ValueError("cost_usd 不允许为负数")


def _quantile(values: list[float], probability: float) -> float | None:
    if not values:
        return None
    ordered = sorted(values)
    position = (len(ordered) - 1) * probability
    lower = math.floor(position)
    upper = math.ceil(position)
    if lower == upper:
        return ordered[lower]
    fraction = position - lower
    return ordered[lower] * (1 - fraction) + ordered[upper] * fraction


def aggregate_candidate_metrics(
    candidate_id: str,
    attempts: list[AttemptScore],
    *,
    bootstrap_seed: int = 42,
    bootstrap_samples: int = 2_000,
) -> CandidateMetrics:
    """排除 warm-up，失败记零质量，并对缺失成本保持 unknown。"""

    formal = [attempt for attempt in attempts if not attempt.warmup]
    if not formal:
        raise ValueError("候选至少需要一个正式 Attempt")
    successes = [attempt for attempt in formal if attempt.status is AttemptStatus.SUCCEEDED]
    quality_values = [
        attempt.quality
        if attempt.status is AttemptStatus.SUCCEEDED and attempt.quality is not None
        else 0.0
        for attempt in formal
    ]
    interval = bootstrap_mean_ci(
        quality_values,
        seed=bootstrap_seed,
        samples=bootstrap_samples,
    )
    latencies = [
        attempt.latency_ms
        for attempt in successes
        if attempt.latency_ms is not None
    ]
    success_count = len(successes)

    all_costs_known = all(attempt.cost_usd is not None for attempt in formal)
    cost_per_success: float | None = None
    cost_source = CostSource.UNKNOWN
    if all_costs_known and success_count:
        cost_per_success = sum(attempt.cost_usd or 0 for attempt in formal) / success_count
        cost_source = (
            CostSource.ESTIMATED
            if any(attempt.cost_source is CostSource.ESTIMATED for attempt in formal)
            else CostSource.ACTUAL
        )

    count = len(formal)
    return CandidateMetrics(
        candidate_id=candidate_id,
        quality=interval.mean,
        quality_ci_low=interval.low,
        quality_ci_high=interval.high,
        schema_pass_rate=sum(attempt.schema_passed for attempt in formal) / count,
        critical_rule_pass_rate=(
            sum(attempt.critical_rules_passed for attempt in formal) / count
        ),
        coverage=success_count / count,
        p50_latency_ms=_quantile(latencies, 0.5),
        p95_latency_ms=_quantile(latencies, 0.95),
        cost_per_success_usd=cost_per_success,
        cost_source=cost_source,
        eligible=True,
    )


__all__ = ["AttemptScore", "aggregate_candidate_metrics"]
