from __future__ import annotations

from collections.abc import Mapping

from leanc.rules.clang_tree import IMPLICIT_CAST, INITIALISER_LIST, IntegerType, Wrap, children, spelled_type
from leanc.rules.constant_values import DOUBLE, FLOAT, FLOAT_TO_INTEGER, EvaluatedCode
from leanc.rules.inserted_checks import CHECKED_VALUE, OUT_OF_RANGE, checked_value

__all__ = ["float_to_integer_checks", "range_test"]

MANTISSA_BITS = 53
END_OF_AN_ARRAY_TYPE = "]"
OUTSIDE = "`{code}` converts a constant that does not fit the integer type, which is undefined"
UNKNOWN = (
    "Lean C cannot tell whether the value of `{code}` fits the integer type: in a static initialiser and in other constants it reads only "
    "numbers, enumerators, conversions to a wider or floating-point type and + - * /, elsewhere only float, double and the integer types; "
    "write an integer constant"
)


def range_test(name: str, kind: IntegerType) -> str:
    low, stop = kind.values.start, kind.values.stop
    above = f"> {low - 1}.0" if low == 0 or kind.bits < MANTISSA_BITS else f">= {low}.0"
    return f"{name} {above} && {name} < {stop}.0"


def _initialises_a_record(node: dict) -> bool:
    return node["kind"] == INITIALISER_LIST and not spelled_type(node.get("type")).endswith(END_OF_AN_ARRAY_TYPE)


def float_to_integer_checks(code: EvaluatedCode, bit_fields: Mapping[int, IntegerType]) -> tuple[Wrap, ...]:
    checks: list[Wrap] = []
    listed: set[int] = set()
    for node, is_constant in code.evaluated:
        kind = code.integers.get(spelled_type(node.get("type")))
        if _initialises_a_record(node):
            listed |= {id(element) for element in children(node) if element["kind"] == IMPLICIT_CAST}
        if node.get("castKind") != FLOAT_TO_INTEGER:
            continue
        [operand] = children(node)
        value = code.value(operand)
        if kind is None or (value is None and (is_constant or spelled_type(operand.get("type")) not in (FLOAT, DOUBLE))):
            raise code.refusal(UNKNOWN, node)
        if id(node) in listed:
            checks.append(Wrap.cast(operand, kind))
        limits = bit_fields.get(id(node), kind)
        if value is None:
            checks.append(checked_value(operand, DOUBLE, range_test(CHECKED_VALUE, limits), OUT_OF_RANGE))
        elif not limits.values.start - 1 < value < limits.values.stop:
            raise code.refusal(OUTSIDE, node)
    return tuple(checks)
