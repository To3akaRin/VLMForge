"""Evaluator 插件协议与确定性内置实现。"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Protocol

from vlmforge.domain.models import BusinessRule, EvaluationResult
from vlmforge.evaluation.core import (
    evaluate_business_rules,
    evaluate_json_schema,
    field_metrics,
)


@dataclass(frozen=True, slots=True)
class EvaluatorInput:
    output: dict[str, Any]
    schema: dict[str, Any]
    expected: dict[str, Any] | None = None
    rules: tuple[BusinessRule, ...] = ()


class Evaluator(Protocol):
    """第三方评测器的最小稳定扩展协议。"""

    @property
    def name(self) -> str: ...

    def evaluate(self, value: EvaluatorInput) -> list[EvaluationResult]: ...


class DeterministicEvaluator:
    """内置 Schema、业务规则与字段 F1 评测器。"""

    @property
    def name(self) -> str:
        return "deterministic"

    def evaluate(self, value: EvaluatorInput) -> list[EvaluationResult]:
        results = [evaluate_json_schema(value.output, value.schema)]
        results.extend(evaluate_business_rules(value.output, value.rules))
        if value.expected is not None:
            metrics = field_metrics(value.output, value.expected)
            results.append(
                EvaluationResult(
                    evaluator="field_match",
                    score=metrics.f1,
                    passed=bool(metrics.exact_match),
                    details={
                        "exact_match": metrics.exact_match,
                        "matched": metrics.matched,
                        "predicted": metrics.predicted,
                        "expected": metrics.expected,
                        "precision": metrics.precision,
                        "recall": metrics.recall,
                        "f1": metrics.f1,
                    },
                )
            )
        return results


__all__ = ["DeterministicEvaluator", "Evaluator", "EvaluatorInput"]
