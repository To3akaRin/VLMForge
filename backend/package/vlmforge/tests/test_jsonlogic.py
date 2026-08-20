from __future__ import annotations

import pytest

from vlmforge.evaluation import JsonLogicError, evaluate_jsonlogic


@pytest.mark.parametrize(
    ("expression", "data", "expected"),
    [
        ({"var": "product.color"}, {"product": {"color": "blue"}}, "blue"),
        ({"var": ["missing", "fallback"]}, {}, "fallback"),
        ({"===": [1, 1]}, {}, True),
        ({"===": [1, True]}, {}, False),
        ({"!==": [1, True]}, {}, True),
        ({">=": [{"var": "score"}, 0.9]}, {"score": 0.95}, True),
        ({"!": [{"var": "enabled"}]}, {"enabled": False}, True),
        ({"!!": ["value"]}, {}, True),
        ({"in": ["blue", ["red", "blue"]]}, {}, True),
        ({"cat": ["SKU-", {"var": "sku"}]}, {"sku": 42}, "SKU-42"),
        ({"+": [1, 2, 3]}, {}, 6.0),
        ({"-": [5, 2, 1]}, {}, 2.0),
        ({"*": [2, 3]}, {}, 6.0),
        ({"/": [8, 2]}, {}, 4.0),
        ({"%": [7, 4]}, {}, 3.0),
        ({"min": [3, 1, 2]}, {}, 1.0),
        ({"max": [3, 1, 2]}, {}, 3.0),
        ({"missing": ["a", "b"]}, {"a": 1}, ["b"]),
        ({"missing_some": [1, ["a", "b"]]}, {"a": 1}, []),
        ({"if": [{"var": "ok"}, "yes", "no"]}, {"ok": True}, "yes"),
        ({"all": [[1, 2, 3], {">": [{"var": ""}, 0]}]}, {}, True),
        ({"some": [[1, 2, 3], {"==": [{"var": ""}, 2]}]}, {}, True),
        ({"none": [[1, 2, 3], {"<": [{"var": ""}, 0]}]}, {}, True),
        ({"map": [[1, 2], {"*": [{"var": ""}, 2]}]}, {}, [2.0, 4.0]),
        ({"filter": [[1, 2, 3], {">": [{"var": ""}, 1]}]}, {}, [2, 3]),
        (
            {
                "reduce": [
                    [1, 2, 3],
                    {"+": [{"var": "accumulator"}, {"var": "current"}]},
                    0,
                ]
            },
            {},
            6.0,
        ),
        ({"merge": [[1, 2], 3, [4]]}, {}, [1, 2, 3, 4]),
        ({"substr": ["abcdef", 1, 3]}, {}, "bcd"),
        ({"and": [False, {"unknown": []}]}, {}, False),
        ({"or": [True, {"unknown": []}]}, {}, True),
    ],
)
def test_jsonlogic_supported_operators(
    expression: dict[str, object], data: object, expected: object
) -> None:
    assert evaluate_jsonlogic(expression, data) == expected


@pytest.mark.parametrize(
    ("expression", "error_code"),
    [
        ({"unknown": []}, "unsupported_operator"),
        ({"/": [1, 0]}, "division_by_zero"),
        ({">": [1]}, "arity_error"),
        ({"+": [1, "bad"]}, "type_error"),
        ({"a": 1, "b": 2}, "invalid_expression"),
    ],
)
def test_jsonlogic_rejects_unsafe_or_invalid_expressions(
    expression: dict[str, object], error_code: str
) -> None:
    with pytest.raises(JsonLogicError) as captured:
        evaluate_jsonlogic(expression, {})
    assert captured.value.code == error_code


def test_jsonlogic_enforces_operation_and_depth_limits() -> None:
    with pytest.raises(JsonLogicError, match="运算数量"):
        evaluate_jsonlogic({"and": [{"!!": [1]}, {"!!": [1]}]}, {}, max_operations=1)

    expression: dict[str, object] = {"!!": [{"!!": [{"!!": [True]}]}]}
    with pytest.raises(JsonLogicError, match="嵌套深度"):
        evaluate_jsonlogic(expression, {}, max_depth=1)
