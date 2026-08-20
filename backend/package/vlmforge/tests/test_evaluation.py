from __future__ import annotations

import pytest

from vlmforge.domain.models import AttemptStatus, BusinessRule, CostSource, RuleSeverity
from vlmforge.evaluation import (
    AttemptScore,
    DeterministicEvaluator,
    EvaluatorInput,
    aggregate_candidate_metrics,
    bootstrap_mean_ci,
    evaluate_business_rules,
    evaluate_json_schema,
    exact_consistency,
    field_metrics,
    inspect_schema_compatibility,
    parse_json_object,
)


def test_parse_json_object_accepts_fenced_object() -> None:
    assert parse_json_object("```json\n{\"category\": \"shirt\"}\n```") == {
        "category": "shirt"
    }


@pytest.mark.parametrize("value", ["not json", "[]", "{\"a\": 1} trailing"])
def test_parse_json_object_rejects_non_object_or_trailing_content(value: str) -> None:
    with pytest.raises(ValueError):
        parse_json_object(value)


def test_schema_evaluator_uses_draft_2020_12() -> None:
    schema = {
        "$schema": "https://json-schema.org/draft/2020-12/schema",
        "type": "object",
        "properties": {"size": {"type": "integer", "minimum": 1}},
        "required": ["size"],
        "additionalProperties": False,
    }

    passed = evaluate_json_schema({"size": 2}, schema)
    failed = evaluate_json_schema({"size": 0, "extra": True}, schema)

    assert passed.passed is True
    assert failed.passed is False
    assert failed.score == 0
    assert len(failed.details["errors"]) == 2


def test_jsonlogic_business_rules_do_not_execute_python() -> None:
    rules = [
        BusinessRule(
            id="valid_pair",
            severity=RuleSeverity.CRITICAL,
            description="鞋类必须存在尺码",
            logic={
                "or": [
                    {"!=": [{"var": "category"}, "shoes"]},
                    {"in": [{"var": "size"}, [38, 39, 40]]},
                ]
            },
        )
    ]

    results = evaluate_business_rules({"category": "shoes", "size": 39}, rules)

    assert results[0].passed is True
    malicious = BusinessRule(
        id="bad",
        severity=RuleSeverity.WARNING,
        description="未知运算符",
        logic={"__import__": ["os"]},
    )
    result = evaluate_business_rules({}, [malicious])[0]
    assert result.passed is False
    assert result.details["error_type"] == "unsupported_operator"


def test_field_metrics_include_nested_paths_and_values() -> None:
    metrics = field_metrics(
        {"category": "shirt", "attributes": {"color": "blue", "size": "M"}},
        {"category": "shirt", "attributes": {"color": "red", "size": "M"}},
    )

    assert metrics.exact_match == 0
    assert metrics.matched == 2
    assert metrics.predicted == 3
    assert metrics.expected == 3
    assert metrics.precision == pytest.approx(2 / 3)
    assert metrics.recall == pytest.approx(2 / 3)
    assert metrics.f1 == pytest.approx(2 / 3)


def test_consistency_and_bootstrap_are_deterministic() -> None:
    consistency = exact_consistency([{"x": 1}, {"x": 1}, {"x": 2}])
    first = bootstrap_mean_ci([1, 0, 1, 1], seed=7, samples=500)
    second = bootstrap_mean_ci([1, 0, 1, 1], seed=7, samples=500)

    assert consistency.unique_outputs == 2
    assert consistency.modal_fraction == pytest.approx(2 / 3)
    assert consistency.pairwise_agreement == pytest.approx(1 / 3)
    assert first == second
    assert first.low <= first.mean <= first.high


def test_schema_compatibility_reports_advanced_native_keywords() -> None:
    issues = inspect_schema_compatibility(
        {
            "type": "object",
            "properties": {"code": {"type": "string"}},
            "patternProperties": {"^x-": {"type": "string"}},
            "unevaluatedProperties": False,
        }
    )

    assert {(issue.keyword, issue.path) for issue in issues} == {
        ("patternProperties", "$"),
        ("unevaluatedProperties", "$"),
    }


def test_candidate_aggregation_excludes_warmup_and_never_treats_unknown_cost_as_zero() -> None:
    attempts = [
        AttemptScore(
            status=AttemptStatus.SUCCEEDED,
            quality=1,
            schema_passed=True,
            critical_rules_passed=True,
            latency_ms=9999,
            cost_usd=9,
            cost_source=CostSource.ACTUAL,
            warmup=True,
        ),
        AttemptScore(
            status=AttemptStatus.SUCCEEDED,
            quality=1,
            schema_passed=True,
            critical_rules_passed=True,
            latency_ms=100,
            cost_usd=0.02,
            cost_source=CostSource.ACTUAL,
        ),
        AttemptScore(
            status=AttemptStatus.SUCCEEDED,
            quality=0.5,
            schema_passed=False,
            critical_rules_passed=True,
            latency_ms=200,
            cost_usd=None,
            cost_source=CostSource.UNKNOWN,
        ),
        AttemptScore(
            status=AttemptStatus.FAILED,
            quality=None,
            schema_passed=False,
            critical_rules_passed=False,
            latency_ms=None,
            cost_usd=None,
            cost_source=CostSource.UNKNOWN,
        ),
    ]

    result = aggregate_candidate_metrics("candidate", attempts, bootstrap_samples=200)

    assert result.coverage == pytest.approx(2 / 3)
    assert result.quality == pytest.approx(0.5)
    assert result.schema_pass_rate == pytest.approx(1 / 3)
    assert result.critical_rule_pass_rate == pytest.approx(2 / 3)
    assert result.p50_latency_ms == 150
    assert result.p95_latency_ms == 195
    assert result.cost_per_success_usd is None
    assert result.cost_source is CostSource.UNKNOWN


def test_deterministic_evaluator_combines_schema_rules_and_field_metrics() -> None:
    value = EvaluatorInput(
        output={"category": "shirt"},
        schema={
            "type": "object",
            "properties": {"category": {"type": "string"}},
            "required": ["category"],
        },
        expected={"category": "shirt"},
        rules=(
            BusinessRule(
                id="category",
                severity=RuleSeverity.CRITICAL,
                description="品类正确",
                logic={"==": [{"var": "category"}, "shirt"]},
            ),
        ),
    )

    results = DeterministicEvaluator().evaluate(value)

    assert DeterministicEvaluator().name == "deterministic"
    assert [result.evaluator for result in results] == [
        "json_schema_draft_2020_12",
        "business_rule:category",
        "field_match",
    ]
    assert all(result.passed for result in results)


def test_empty_and_single_consistency_and_invalid_bootstrap_inputs() -> None:
    assert exact_consistency([]).pairwise_agreement == 0
    assert exact_consistency([{"x": 1}]).pairwise_agreement == 1

    with pytest.raises(ValueError, match="至少需要"):
        bootstrap_mean_ci([])
    with pytest.raises(ValueError, match="confidence"):
        bootstrap_mean_ci([1], confidence=1)
