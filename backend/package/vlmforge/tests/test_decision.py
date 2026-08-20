from __future__ import annotations

from datetime import UTC, datetime

from vlmforge.decision import build_decision_report
from vlmforge.domain.models import (
    CandidateMetrics,
    CostSource,
    DecisionGates,
    DecisionObjective,
    DecisionSpec,
)


def _metrics(
    candidate_id: str,
    *,
    quality: float,
    latency: float | None,
    cost: float | None,
    schema: float = 1.0,
) -> CandidateMetrics:
    return CandidateMetrics(
        candidate_id=candidate_id,
        quality=quality,
        quality_ci_low=max(0, quality - 0.05),
        quality_ci_high=min(1, quality + 0.05),
        schema_pass_rate=schema,
        critical_rule_pass_rate=1,
        coverage=1,
        p50_latency_ms=latency,
        p95_latency_ms=latency,
        cost_per_success_usd=cost,
        cost_source=CostSource.ACTUAL if cost is not None else CostSource.UNKNOWN,
        eligible=True,
    )


def test_gates_pareto_recommendation_and_digest_are_stable() -> None:
    candidates = [
        _metrics("balanced", quality=0.92, latency=800, cost=0.02),
        _metrics("cheap", quality=0.90, latency=900, cost=0.01),
        _metrics("slow", quality=0.95, latency=2000, cost=0.03),
        _metrics("invalid", quality=0.99, latency=500, cost=0.001, schema=0.5),
    ]
    spec = DecisionSpec(
        gates=DecisionGates(min_schema_pass_rate=0.9, max_p95_latency_ms=1500),
        objective=DecisionObjective.COST,
        tie_breakers=[DecisionObjective.LATENCY],
    )
    now = datetime(2026, 8, 19, tzinfo=UTC)

    first = build_decision_report("run-1", candidates, spec, generated_at=now)
    second = build_decision_report("run-1", list(reversed(candidates)), spec, generated_at=now)

    by_id = {item.candidate_id: item for item in first.candidates}
    assert by_id["invalid"].eligible is False
    assert by_id["slow"].eligible is False
    assert by_id["balanced"].pareto is True
    assert by_id["cheap"].pareto is True
    assert first.recommended_candidate_id == "cheap"
    assert first.report_digest == second.report_digest


def test_unknown_cost_cannot_pass_budget_gate() -> None:
    spec = DecisionSpec(
        gates=DecisionGates(max_cost_per_success_usd=0.1),
        objective=DecisionObjective.COST,
    )

    report = build_decision_report(
        "run-unknown", [_metrics("unknown", quality=1, latency=100, cost=None)], spec
    )

    assert report.candidates[0].eligible is False
    assert "cost_unknown" in report.candidates[0].rejection_reasons
    assert report.recommended_candidate_id is None


def test_quality_objective_uses_latency_tie_breaker_and_marks_dominated_candidate() -> None:
    spec = DecisionSpec(
        gates=DecisionGates(),
        objective=DecisionObjective.QUALITY,
        tie_breakers=[DecisionObjective.LATENCY],
    )
    report = build_decision_report(
        "run-quality",
        [
            _metrics("fast", quality=0.9, latency=100, cost=0.01),
            _metrics("slow", quality=0.9, latency=200, cost=0.01),
            _metrics("high", quality=0.95, latency=300, cost=0.02),
        ],
        spec,
    )

    by_id = {item.candidate_id: item for item in report.candidates}
    assert by_id["slow"].pareto is False
    assert by_id["fast"].pareto is True
    assert by_id["high"].pareto is True
    assert report.recommended_candidate_id == "high"
    assert "质量最高" in (report.recommendation_reason or "")


def test_all_hard_gates_emit_explicit_rejection_reasons() -> None:
    metric = _metrics("bad", quality=0.5, latency=None, cost=None, schema=0.5).model_copy(
        update={"critical_rule_pass_rate": 0.4, "coverage": 0.3}
    )
    spec = DecisionSpec(
        gates=DecisionGates(
            min_schema_pass_rate=0.9,
            min_critical_rule_pass_rate=0.9,
            min_coverage=0.9,
            max_p95_latency_ms=100,
            max_cost_per_success_usd=0.01,
        ),
        objective=DecisionObjective.LATENCY,
    )

    report = build_decision_report("run-gates", [metric], spec)

    reasons = report.candidates[0].rejection_reasons
    assert len(reasons) == 5
    assert "p95_latency_unknown" in reasons
    assert "cost_unknown" in reasons


def test_duplicate_candidate_ids_are_rejected() -> None:
    metric = _metrics("same", quality=1, latency=1, cost=1)
    spec = DecisionSpec(gates=DecisionGates(), objective=DecisionObjective.COST)

    try:
        build_decision_report("run", [metric, metric], spec)
    except ValueError as exc:
        assert "candidate_id" in str(exc)
    else:
        raise AssertionError("duplicate candidate IDs should fail")
