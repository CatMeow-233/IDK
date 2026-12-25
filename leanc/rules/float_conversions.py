from __future__ import annotations

from leanc.rules.clang_tree import COMPOUND_ASSIGNMENT, IntegerType, Wrap, children, spelled_type
from leanc.rules.constant_values import DOUBLE, FLOAT, FLOAT_TO_INTEGER, EvaluatedCode
from leanc.rules.inserted_checks import CHECKED_VALUE, OUT_OF_RANGE, checked_value

__all__ = ["float_to_integer_checks"]

MANTISSA_BITS = 53
IN_PLACE = "`{code}` converts a floating-point value in place, which Lean C cannot check; write `x = x + y` instead of `x += y`"
OUTSIDE = "`{code}` converts a constant that does not fit the integer type, which is undefined"
UNKNOWN = (
    "Lean C cannot tell whether the value of `{code}` fits the integer type: in a static initialiser and in other constants it reads only "
    "numbers, enumerators, conversions to a wider or floating-point type and + - * /, elsewhere only float, double and the integer types; "
    "write an integer constant"
)


def _is_floating(described: object) -> bool:
    return any(spelled_type(described).endswith(name) for name in ("float", "double", "_Float16", "__float128"))


def _range_test(name: str, kind: IntegerType) -> str:
    low, stop = kind.values.start, kind.values.stop
    above = f"> {low - 1}.0" if low == 0 or kind.bits < MANTISSA_BITS else f">= {low}.0"
    return f"{name} {above} && {name} < {stop}.0"


def float_to_integer_checks(code: EvaluatedCode) -> tuple[Wrap, ...]:
    checks: list[Wrap] = []
    for node, is_constant in code.evaluated:
        kind = code.integers.get(spelled_type(node.get("type")))
        if node["kind"] == COMPOUND_ASSIGNMENT and _is_floating(node.get("computeResultType")) and not _is_floating(node.get("type")):
            raise code.refusal(IN_PLACE, node)
        if node.get("castKind") != FLOAT_TO_INTEGER:
            continue
        [operand] = children(node)
        value = code.value(operand)
        if kind is None or (value is None and (is_constant or spelled_type(operand.get("type")) not in (FLOAT, DOUBLE))):
            raise code.refusal(UNKNOWN, node)
        if value is None:
            checks.append(checked_value(operand, DOUBLE, _range_test(CHECKED_VALUE, kind), OUT_OF_RANGE))
        elif not kind.values.start - 1 < value < kind.values.stop:
            raise code.refusal(OUTSIDE, node)
    return tuple(checks)
