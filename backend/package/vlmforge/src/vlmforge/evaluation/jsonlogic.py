"""无 ``eval`` 的受限 JSONLogic 解释器。"""

from __future__ import annotations

import math
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Any


@dataclass(frozen=True, slots=True)
class JsonLogicError(ValueError):
    """业务规则表达式不可安全执行。"""

    code: str
    message: str

    def __str__(self) -> str:
        return self.message


@dataclass(slots=True)
class _Budget:
    remaining: int

    def consume(self) -> None:
        self.remaining -= 1
        if self.remaining < 0:
            raise JsonLogicError("operation_limit", "JSONLogic 运算数量超过安全上限")


def _truthy(value: Any) -> bool:
    if value is None or value is False:
        return False
    if isinstance(value, (int, float)) and value == 0:
        return False
    return not (value == "" or value == [])


def _as_args(value: Any) -> list[Any]:
    return list(value) if isinstance(value, list) else [value]


def _resolve_var(data: Any, path: str, default: Any = None) -> Any:
    if path == "":
        return data
    current = data
    for part in path.split("."):
        if isinstance(current, Mapping):
            if part not in current:
                return default
            current = current[part]
        elif isinstance(current, Sequence) and not isinstance(current, (str, bytes, bytearray)):
            try:
                current = current[int(part)]
            except (ValueError, IndexError):
                return default
        else:
            return default
    return current


def _numeric(value: Any) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise JsonLogicError("type_error", "算术运算只接受数字")
    result = float(value)
    if not math.isfinite(result):
        raise JsonLogicError("type_error", "算术运算不接受无穷大或 NaN")
    return result


def _evaluate(
    expression: Any,
    data: Any,
    *,
    depth: int,
    max_depth: int,
    budget: _Budget,
) -> Any:
    if depth > max_depth:
        raise JsonLogicError("depth_limit", "JSONLogic 嵌套深度超过安全上限")
    if not isinstance(expression, dict):
        if isinstance(expression, list):
            return [
                _evaluate(item, data, depth=depth + 1, max_depth=max_depth, budget=budget)
                for item in expression
            ]
        return expression
    if len(expression) != 1:
        raise JsonLogicError("invalid_expression", "JSONLogic 对象必须且只能包含一个运算符")
    budget.consume()
    operator, raw_args = next(iter(expression.items()))
    args = _as_args(raw_args)

    if operator == "var":
        path = args[0] if args else ""
        if not isinstance(path, str):
            raise JsonLogicError("type_error", "var 路径必须是字符串")
        default = args[1] if len(args) > 1 else None
        return _resolve_var(data, path, default)

    if operator in {"and", "or"}:
        result: Any = operator == "and"
        for arg in args:
            result = _evaluate(
                arg, data, depth=depth + 1, max_depth=max_depth, budget=budget
            )
            if operator == "and" and not _truthy(result):
                return result
            if operator == "or" and _truthy(result):
                return result
        return result

    if operator == "if":
        for index in range(0, len(args) - 1, 2):
            condition = _evaluate(
                args[index], data, depth=depth + 1, max_depth=max_depth, budget=budget
            )
            if _truthy(condition):
                return _evaluate(
                    args[index + 1],
                    data,
                    depth=depth + 1,
                    max_depth=max_depth,
                    budget=budget,
                )
        if len(args) % 2 == 1:
            return _evaluate(
                args[-1], data, depth=depth + 1, max_depth=max_depth, budget=budget
            )
        return None

    if operator in {"all", "some", "none", "map", "filter", "reduce"}:
        minimum_args = 3 if operator == "reduce" else 2
        if len(args) < minimum_args:
            raise JsonLogicError("arity_error", f"{operator} 参数数量不足")
        collection = _evaluate(
            args[0], data, depth=depth + 1, max_depth=max_depth, budget=budget
        )
        if not isinstance(collection, list):
            raise JsonLogicError("type_error", f"{operator} 的第一个参数必须是数组")
        expression = args[1]
        if operator == "all":
            return bool(collection) and all(
                _truthy(
                    _evaluate(
                        expression,
                        item,
                        depth=depth + 1,
                        max_depth=max_depth,
                        budget=budget,
                    )
                )
                for item in collection
            )
        if operator == "some":
            return any(
                _truthy(
                    _evaluate(
                        expression,
                        item,
                        depth=depth + 1,
                        max_depth=max_depth,
                        budget=budget,
                    )
                )
                for item in collection
            )
        if operator == "none":
            return not any(
                _truthy(
                    _evaluate(
                        expression,
                        item,
                        depth=depth + 1,
                        max_depth=max_depth,
                        budget=budget,
                    )
                )
                for item in collection
            )
        if operator == "map":
            return [
                _evaluate(
                    expression,
                    item,
                    depth=depth + 1,
                    max_depth=max_depth,
                    budget=budget,
                )
                for item in collection
            ]
        if operator == "filter":
            return [
                item
                for item in collection
                if _truthy(
                    _evaluate(
                        expression,
                        item,
                        depth=depth + 1,
                        max_depth=max_depth,
                        budget=budget,
                    )
                )
            ]
        accumulator = _evaluate(
            args[2], data, depth=depth + 1, max_depth=max_depth, budget=budget
        )
        for item in collection:
            accumulator = _evaluate(
                expression,
                {"current": item, "accumulator": accumulator},
                depth=depth + 1,
                max_depth=max_depth,
                budget=budget,
            )
        return accumulator

    values = [
        _evaluate(arg, data, depth=depth + 1, max_depth=max_depth, budget=budget)
        for arg in args
    ]

    if operator in {"==", "===", "!=", "!==", ">", ">=", "<", "<="}:
        if len(values) != 2:
            raise JsonLogicError("arity_error", f"{operator} 必须有两个参数")
        left, right = values
        try:
            if operator == "==":
                return left == right
            if operator == "===":
                return type(left) is type(right) and left == right
            if operator == "!=":
                return left != right
            if operator == "!==":
                return type(left) is not type(right) or left != right
            if operator == ">":
                return left > right
            if operator == ">=":
                return left >= right
            if operator == "<":
                return left < right
            return left <= right
        except TypeError as exc:
            raise JsonLogicError("type_error", f"{operator} 的参数无法比较") from exc
    if operator in {"!", "!!"}:
        if len(values) != 1:
            raise JsonLogicError("arity_error", f"{operator} 必须有一个参数")
        result = _truthy(values[0])
        return not result if operator == "!" else result
    if operator == "in":
        if len(values) != 2:
            raise JsonLogicError("arity_error", "in 必须有两个参数")
        needle, container = values
        if isinstance(container, (str, list, tuple, dict)):
            return needle in container
        raise JsonLogicError("type_error", "in 的第二个参数必须是字符串、数组或对象")
    if operator == "cat":
        return "".join(str(value) for value in values)
    if operator == "merge":
        merged: list[Any] = []
        for value in values:
            merged.extend(value if isinstance(value, list) else [value])
        return merged
    if operator == "substr":
        if len(values) not in {2, 3} or not isinstance(values[0], str):
            raise JsonLogicError("type_error", "substr 需要字符串、起点和可选长度")
        start = int(_numeric(values[1]))
        if len(values) == 2:
            return values[0][start:]
        length = int(_numeric(values[2]))
        end = start + length if length >= 0 else len(values[0]) + length
        return values[0][start:end]
    if operator in {"+", "-", "*", "/", "%", "min", "max"}:
        numbers = [_numeric(value) for value in values]
        if not numbers:
            raise JsonLogicError("arity_error", f"{operator} 至少需要一个参数")
        if operator == "+":
            return sum(numbers)
        if operator == "-":
            return -numbers[0] if len(numbers) == 1 else numbers[0] - sum(numbers[1:])
        if operator == "*":
            return math.prod(numbers)
        if operator in {"/", "%"}:
            if len(numbers) != 2:
                raise JsonLogicError("arity_error", f"{operator} 必须有两个参数")
            if numbers[1] == 0:
                raise JsonLogicError("division_by_zero", "业务规则不允许除以零")
            return numbers[0] / numbers[1] if operator == "/" else numbers[0] % numbers[1]
        return min(numbers) if operator == "min" else max(numbers)
    if operator == "missing":
        return [str(path) for path in values if _resolve_var(data, str(path), None) is None]
    if operator == "missing_some":
        if len(values) != 2 or not isinstance(values[1], list):
            raise JsonLogicError("type_error", "missing_some 需要数量和字段数组")
        minimum = int(_numeric(values[0]))
        missing = [
            str(path) for path in values[1] if _resolve_var(data, str(path), None) is None
        ]
        return missing if len(values[1]) - len(missing) < minimum else []

    raise JsonLogicError("unsupported_operator", f"不支持的 JSONLogic 运算符: {operator}")


def evaluate_jsonlogic(
    expression: dict[str, Any],
    data: Any,
    *,
    max_depth: int = 32,
    max_operations: int = 1_000,
) -> Any:
    """在深度与运算预算内执行白名单 JSONLogic。"""

    if max_depth < 1 or max_operations < 1:
        raise ValueError("安全上限必须大于零")
    return _evaluate(
        expression,
        data,
        depth=0,
        max_depth=max_depth,
        budget=_Budget(max_operations),
    )


__all__ = ["JsonLogicError", "evaluate_jsonlogic"]
