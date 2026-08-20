"""硬约束、三维 Pareto 与可解释推荐。"""

from __future__ import annotations

import hashlib
from datetime import UTC, datetime

from vlmforge.domain.models import (
    CandidateMetrics,
    DecisionGates,
    DecisionObjective,
    DecisionReport,
    DecisionSpec,
)
from vlmforge.evaluation import canonical_json


def _threshold_reason(name: str, actual: float, operator: str, expected: float) -> str:
    return f"{name}{operator}{expected:.6f}(actual={actual:.6f})"


def apply_hard_gates(metrics: CandidateMetrics, gates: DecisionGates) -> CandidateMetrics:
    """按声明的硬约束判断候选是否合格，缺失的受约束指标直接失败。"""

    reasons: list[str] = []
    if gates.min_schema_pass_rate is not None and (
        metrics.schema_pass_rate < gates.min_schema_pass_rate
    ):
        reasons.append(
            _threshold_reason(
                "schema_pass_rate", metrics.schema_pass_rate, "<", gates.min_schema_pass_rate
            )
        )
    if gates.min_critical_rule_pass_rate is not None and (
        metrics.critical_rule_pass_rate < gates.min_critical_rule_pass_rate
    ):
        reasons.append(
            _threshold_reason(
                "critical_rule_pass_rate",
                metrics.critical_rule_pass_rate,
                "<",
                gates.min_critical_rule_pass_rate,
            )
        )
    if gates.min_coverage is not None and metrics.coverage < gates.min_coverage:
        reasons.append(
            _threshold_reason("coverage", metrics.coverage, "<", gates.min_coverage)
        )
    if gates.max_p95_latency_ms is not None:
        if metrics.p95_latency_ms is None:
            reasons.append("p95_latency_unknown")
        elif metrics.p95_latency_ms > gates.max_p95_latency_ms:
            reasons.append(
                _threshold_reason(
                    "p95_latency_ms",
                    metrics.p95_latency_ms,
                    ">",
                    gates.max_p95_latency_ms,
                )
            )
    if gates.max_cost_per_success_usd is not None:
        if metrics.cost_per_success_usd is None:
            reasons.append("cost_unknown")
        elif metrics.cost_per_success_usd > gates.max_cost_per_success_usd:
            reasons.append(
                _threshold_reason(
                    "cost_per_success_usd",
                    metrics.cost_per_success_usd,
                    ">",
                    gates.max_cost_per_success_usd,
                )
            )
    return metrics.model_copy(
        update={"eligible": not reasons, "pareto": False, "rejection_reasons": reasons}
    )


def _complete(metric: CandidateMetrics) -> bool:
    return metric.p95_latency_ms is not None and metric.cost_per_success_usd is not None


def _dominates(left: CandidateMetrics, right: CandidateMetrics) -> bool:
    if not _complete(left) or not _complete(right):
        return False
    assert left.p95_latency_ms is not None
    assert right.p95_latency_ms is not None
    assert left.cost_per_success_usd is not None
    assert right.cost_per_success_usd is not None
    no_worse = (
        left.quality >= right.quality
        and left.p95_latency_ms <= right.p95_latency_ms
        and left.cost_per_success_usd <= right.cost_per_success_usd
    )
    strictly_better = (
        left.quality > right.quality
        or left.p95_latency_ms < right.p95_latency_ms
        or left.cost_per_success_usd < right.cost_per_success_usd
    )
    return no_worse and strictly_better


def mark_pareto(candidates: list[CandidateMetrics]) -> list[CandidateMetrics]:
    """标记质量最大、P95 与成本最小的三维 Pareto 前沿。"""

    eligible = [
        candidate for candidate in candidates if candidate.eligible and _complete(candidate)
    ]
    front = {
        candidate.candidate_id
        for candidate in eligible
        if not any(
            other.candidate_id != candidate.candidate_id and _dominates(other, candidate)
            for other in eligible
        )
    }
    return [
        candidate.model_copy(update={"pareto": candidate.candidate_id in front})
        for candidate in candidates
    ]


def _objective_value(metric: CandidateMetrics, objective: DecisionObjective) -> float | None:
    if objective is DecisionObjective.QUALITY:
        return -metric.quality
    if objective is DecisionObjective.LATENCY:
        return metric.p95_latency_ms
    return metric.cost_per_success_usd


def recommend_candidate(
    candidates: list[CandidateMetrics], decision: DecisionSpec
) -> CandidateMetrics | None:
    """只在可比较的 Pareto 候选中，按主目标与稳定 tie-breaker 推荐。"""

    pool = [
        candidate
        for candidate in candidates
        if candidate.eligible
        and candidate.pareto
        and _objective_value(candidate, decision.objective) is not None
    ]
    if not pool:
        return None
    ordered_objectives: list[DecisionObjective] = [decision.objective]
    ordered_objectives.extend(
        objective for objective in decision.tie_breakers if objective not in ordered_objectives
    )

    def key(metric: CandidateMetrics) -> tuple[float | str, ...]:
        values: list[float | str] = []
        for objective in ordered_objectives:
            value = _objective_value(metric, objective)
            values.append(value if value is not None else float("inf"))
        values.append(metric.candidate_id)
        return tuple(values)

    return min(pool, key=key)


def _reason(metric: CandidateMetrics, objective: DecisionObjective) -> str:
    if objective is DecisionObjective.COST:
        return (
            "在全部硬约束合格且位于 Pareto 前沿的候选中，单次成功成本最低；"
            f"candidate={metric.candidate_id}, cost_usd={metric.cost_per_success_usd}"
        )
    if objective is DecisionObjective.LATENCY:
        return (
            "在全部硬约束合格且位于 Pareto 前沿的候选中，P95 延迟最低；"
            f"candidate={metric.candidate_id}, p95_ms={metric.p95_latency_ms}"
        )
    return (
        "在全部硬约束合格且位于 Pareto 前沿的候选中，质量最高；"
        f"candidate={metric.candidate_id}, quality={metric.quality}"
    )


def _digest_payload(
    run_id: str,
    candidates: list[CandidateMetrics],
    recommended: CandidateMetrics | None,
    reason: str | None,
) -> dict[str, object]:
    return {
        "run_id": run_id,
        "candidates": [
            candidate.model_dump(mode="json")
            for candidate in sorted(candidates, key=lambda item: item.candidate_id)
        ],
        "recommended_candidate_id": recommended.candidate_id if recommended else None,
        "recommendation_reason": reason,
    }


def build_decision_report(
    run_id: str,
    candidates: list[CandidateMetrics],
    decision: DecisionSpec,
    *,
    generated_at: datetime | None = None,
) -> DecisionReport:
    """构建顺序无关、摘要稳定且完整展示淘汰原因的决策报告。"""

    if len({candidate.candidate_id for candidate in candidates}) != len(candidates):
        raise ValueError("candidate_id 不允许重复")
    gated = [apply_hard_gates(candidate, decision.gates) for candidate in candidates]
    marked = mark_pareto(gated)
    ordered = sorted(marked, key=lambda item: item.candidate_id)
    recommended = recommend_candidate(ordered, decision)
    reason = _reason(recommended, decision.objective) if recommended else None
    payload = _digest_payload(run_id, ordered, recommended, reason)
    digest = hashlib.sha256(canonical_json(payload).encode("utf-8")).hexdigest()
    return DecisionReport(
        run_id=run_id,
        generated_at=generated_at or datetime.now(UTC),
        candidates=ordered,
        recommended_candidate_id=recommended.candidate_id if recommended else None,
        recommendation_reason=reason,
        report_digest=digest,
    )


__all__ = [
    "apply_hard_gates",
    "build_decision_report",
    "mark_pareto",
    "recommend_candidate",
]
