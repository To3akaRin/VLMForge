"""VLMForge 确定性评测公共接口。"""

from vlmforge.evaluation.aggregation import AttemptScore, aggregate_candidate_metrics
from vlmforge.evaluation.core import (
    BootstrapInterval,
    ConsistencyMetrics,
    FieldMetrics,
    bootstrap_mean_ci,
    canonical_json,
    evaluate_business_rules,
    evaluate_json_schema,
    exact_consistency,
    field_metrics,
    parse_json_object,
)
from vlmforge.evaluation.jsonlogic import JsonLogicError, evaluate_jsonlogic
from vlmforge.evaluation.protocol import DeterministicEvaluator, Evaluator, EvaluatorInput
from vlmforge.evaluation.schema_compatibility import (
    SchemaCompatibilityIssue,
    inspect_schema_compatibility,
)

__all__ = [
    "BootstrapInterval",
    "AttemptScore",
    "ConsistencyMetrics",
    "DeterministicEvaluator",
    "Evaluator",
    "EvaluatorInput",
    "FieldMetrics",
    "JsonLogicError",
    "SchemaCompatibilityIssue",
    "aggregate_candidate_metrics",
    "bootstrap_mean_ci",
    "canonical_json",
    "evaluate_business_rules",
    "evaluate_json_schema",
    "evaluate_jsonlogic",
    "exact_consistency",
    "field_metrics",
    "inspect_schema_compatibility",
    "parse_json_object",
]
