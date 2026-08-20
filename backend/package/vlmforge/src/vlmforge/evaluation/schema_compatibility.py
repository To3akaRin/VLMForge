"""JSON Schema 与 Provider 原生 Structured Output 的保守兼容性预检。"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from jsonschema import Draft202012Validator

# 这些关键字在 Draft 2020-12 中有效，但云端原生 Structured Output 的支持经常按端点变化。
# VLMForge 不宣称它们必然不支持，只强制在预检中显式提示并要求核对 Provider 能力。
_PROVIDER_DEPENDENT_KEYWORDS = {
    "$dynamicAnchor",
    "$dynamicRef",
    "contains",
    "contentEncoding",
    "contentMediaType",
    "contentSchema",
    "dependentRequired",
    "dependentSchemas",
    "maxContains",
    "maxProperties",
    "minContains",
    "minProperties",
    "patternProperties",
    "propertyNames",
    "unevaluatedItems",
    "unevaluatedProperties",
    "uniqueItems",
}


@dataclass(frozen=True, slots=True)
class SchemaCompatibilityIssue:
    keyword: str
    path: str
    message: str


def _path(parent: str, part: str) -> str:
    escaped = part.replace("~", "~0").replace("/", "~1")
    return f"{parent}/{escaped}" if parent != "$" else f"$/{escaped}"


def inspect_schema_compatibility(schema: dict[str, Any]) -> tuple[SchemaCompatibilityIssue, ...]:
    """验证 Draft 2020-12，并报告需按 Provider 端点核验的高级关键字。"""

    Draft202012Validator.check_schema(schema)
    issues: list[SchemaCompatibilityIssue] = []

    def visit(value: Any, schema_path: str, *, property_names: bool = False) -> None:
        if isinstance(value, dict):
            for key, child in value.items():
                if not property_names and key in _PROVIDER_DEPENDENT_KEYWORDS:
                    issues.append(
                        SchemaCompatibilityIssue(
                            keyword=key,
                            path=schema_path,
                            message=(
                                f"{key} 的原生 Structured Output 支持依赖具体 Provider 端点，"
                                "必须在运行前核验"
                            ),
                        )
                    )
                visit(
                    child,
                    _path(schema_path, key),
                    property_names=key
                    in {"properties", "patternProperties", "$defs", "definitions"},
                )
        elif isinstance(value, list):
            for index, child in enumerate(value):
                visit(child, _path(schema_path, str(index)))

    visit(schema, "$")
    return tuple(sorted(issues, key=lambda item: (item.path, item.keyword)))


__all__ = ["SchemaCompatibilityIssue", "inspect_schema_compatibility"]
