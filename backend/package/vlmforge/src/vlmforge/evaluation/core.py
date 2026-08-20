"""确定性 JSON、Schema、字段、规则与稳定性评测。"""

from __future__ import annotations

import json
import math
import random
from collections import Counter
from dataclasses import dataclass
from itertools import combinations
from typing import Any

from jsonschema import Draft202012Validator, FormatChecker

from vlmforge.domain.models import BusinessRule, EvaluationResult
from vlmforge.evaluation.jsonlogic import JsonLogicError, evaluate_jsonlogic


@dataclass(frozen=True, slots=True)
class FieldMetrics:
    exact_match: float
    matched: int
    predicted: int
    expected: int
    precision: float
    recall: float
    f1: float


@dataclass(frozen=True, slots=True)
class ConsistencyMetrics:
    unique_outputs: int
    modal_fraction: float
    pairwise_agreement: float


@dataclass(frozen=True, slots=True)
class BootstrapInterval:
    mean: float
    low: float
    high: float
    confidence: float
    samples: int
    seed: int


def canonical_json(value: Any) -> str:
    """生成稳定 JSON；拒绝 NaN/Infinity，避免摘要在平台间漂移。"""

    return json.dumps(
        value,
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
        allow_nan=False,
    )


def parse_json_object(raw: str | bytes | dict[str, Any]) -> dict[str, Any]:
    """严格解析单个 JSON 对象，仅去除常见 Markdown 代码围栏，不做模型输出修复。"""

    if isinstance(raw, dict):
        return raw
    text = raw.decode("utf-8") if isinstance(raw, bytes) else raw
    text = text.strip()
    if text.startswith("```"):
        lines = text.splitlines()
        if len(lines) < 3 or lines[-1].strip() != "```":
            raise ValueError("JSON 代码围栏未闭合")
        opening = lines[0].strip().lower()
        if opening not in {"```", "```json"}:
            raise ValueError("只接受 JSON 代码围栏")
        text = "\n".join(lines[1:-1]).strip()
    decoder = json.JSONDecoder()
    try:
        value, end = decoder.raw_decode(text)
    except json.JSONDecodeError as exc:
        raise ValueError(f"不是有效 JSON: {exc.msg}") from exc
    if text[end:].strip():
        raise ValueError("JSON 对象后存在额外内容")
    if not isinstance(value, dict):
        raise ValueError("模型输出顶层必须是 JSON 对象")
    return value


def _json_path(path: tuple[Any, ...]) -> str:
    if not path:
        return "$"
    result = "$"
    for part in path:
        result += f"[{part}]" if isinstance(part, int) else f".{part}"
    return result


def evaluate_json_schema(output: dict[str, Any], schema: dict[str, Any]) -> EvaluationResult:
    """使用 Draft 2020-12 校验输出，并返回稳定排序的安全错误摘要。"""

    Draft202012Validator.check_schema(schema)
    validator = Draft202012Validator(schema, format_checker=FormatChecker())
    errors = sorted(validator.iter_errors(output), key=lambda item: list(item.absolute_path))
    details = {
        "draft": "2020-12",
        "errors": [
            {
                "path": _json_path(tuple(error.absolute_path)),
                "schema_path": "/".join(str(part) for part in error.absolute_schema_path),
                "validator": error.validator,
                "message": error.message[:500],
            }
            for error in errors[:100]
        ],
        "error_count": len(errors),
        "truncated": len(errors) > 100,
    }
    passed = not errors
    return EvaluationResult(
        evaluator="json_schema_draft_2020_12",
        score=1.0 if passed else 0.0,
        passed=passed,
        details=details,
    )


def evaluate_business_rules(
    output: dict[str, Any], rules: list[BusinessRule] | tuple[BusinessRule, ...]
) -> list[EvaluationResult]:
    """逐条安全执行业务规则；规则错误按失败返回，绝不放行。"""

    results: list[EvaluationResult] = []
    for rule in rules:
        try:
            value = evaluate_jsonlogic(rule.logic, output)
            passed = bool(value)
            details: dict[str, Any] = {
                "rule_id": rule.id,
                "description": rule.description,
                "result": value if isinstance(value, (bool, int, float, str, type(None))) else None,
            }
        except JsonLogicError as exc:
            passed = False
            details = {
                "rule_id": rule.id,
                "description": rule.description,
                "error_type": exc.code,
                "message": exc.message,
            }
        results.append(
            EvaluationResult(
                evaluator=f"business_rule:{rule.id}",
                score=1.0 if passed else 0.0,
                passed=passed,
                severity=rule.severity,
                details=details,
            )
        )
    return results


def _escape_pointer(part: str) -> str:
    return part.replace("~", "~0").replace("/", "~1")


def _flatten(value: Any, path: str = "") -> set[tuple[str, str]]:
    if isinstance(value, dict):
        if not value:
            return {(path or "/", canonical_json(value))}
        result: set[tuple[str, str]] = set()
        for key in sorted(value):
            result.update(_flatten(value[key], f"{path}/{_escape_pointer(str(key))}"))
        return result
    if isinstance(value, list):
        if not value:
            return {(path or "/", canonical_json(value))}
        result = set()
        for index, item in enumerate(value):
            result.update(_flatten(item, f"{path}/{index}"))
        return result
    return {(path or "/", canonical_json(value))}


def field_metrics(predicted: dict[str, Any], expected: dict[str, Any]) -> FieldMetrics:
    """以 JSON Pointer 叶子路径和值计算 exact、precision、recall 与 F1。"""

    predicted_items = _flatten(predicted)
    expected_items = _flatten(expected)
    matched = len(predicted_items & expected_items)
    precision = matched / len(predicted_items) if predicted_items else float(not expected_items)
    recall = matched / len(expected_items) if expected_items else float(not predicted_items)
    f1 = 2 * precision * recall / (precision + recall) if precision + recall else 0.0
    return FieldMetrics(
        exact_match=float(canonical_json(predicted) == canonical_json(expected)),
        matched=matched,
        predicted=len(predicted_items),
        expected=len(expected_items),
        precision=precision,
        recall=recall,
        f1=f1,
    )


def exact_consistency(outputs: list[dict[str, Any]]) -> ConsistencyMetrics:
    """计算重复输出的众数比例与两两完全一致率。"""

    if not outputs:
        return ConsistencyMetrics(unique_outputs=0, modal_fraction=0.0, pairwise_agreement=0.0)
    canonical = [canonical_json(output) for output in outputs]
    counts = Counter(canonical)
    pair_count = math.comb(len(canonical), 2)
    agreements = sum(left == right for left, right in combinations(canonical, 2))
    return ConsistencyMetrics(
        unique_outputs=len(counts),
        modal_fraction=max(counts.values()) / len(canonical),
        pairwise_agreement=agreements / pair_count if pair_count else 1.0,
    )


def _quantile(sorted_values: list[float], probability: float) -> float:
    if len(sorted_values) == 1:
        return sorted_values[0]
    position = (len(sorted_values) - 1) * probability
    lower = math.floor(position)
    upper = math.ceil(position)
    if lower == upper:
        return sorted_values[lower]
    fraction = position - lower
    return sorted_values[lower] * (1 - fraction) + sorted_values[upper] * fraction


def bootstrap_mean_ci(
    values: list[float],
    *,
    confidence: float = 0.95,
    samples: int = 2_000,
    seed: int = 42,
) -> BootstrapInterval:
    """使用固定 PRNG 种子的百分位 Bootstrap 计算均值置信区间。"""

    if not values:
        raise ValueError("Bootstrap 至少需要一个样本")
    if samples < 1:
        raise ValueError("Bootstrap samples 必须大于零")
    if not 0 < confidence < 1:
        raise ValueError("confidence 必须位于 0 与 1 之间")
    if any(not math.isfinite(value) for value in values):
        raise ValueError("Bootstrap 不接受 NaN 或 Infinity")
    randomizer = random.Random(seed)
    size = len(values)
    means = sorted(
        sum(values[randomizer.randrange(size)] for _ in range(size)) / size
        for _ in range(samples)
    )
    alpha = (1 - confidence) / 2
    return BootstrapInterval(
        mean=sum(values) / size,
        low=_quantile(means, alpha),
        high=_quantile(means, 1 - alpha),
        confidence=confidence,
        samples=samples,
        seed=seed,
    )


__all__ = [
    "BootstrapInterval",
    "ConsistencyMetrics",
    "FieldMetrics",
    "bootstrap_mean_ci",
    "canonical_json",
    "evaluate_business_rules",
    "evaluate_json_schema",
    "exact_consistency",
    "field_metrics",
    "parse_json_object",
]
