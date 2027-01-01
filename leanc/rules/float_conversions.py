from __future__ import annotations

import operator
from collections.abc import Iterator
from ctypes import c_float
from dataclasses import dataclass

from leanc.lang.clang_ast import FUNCTION_DECL, STATIC_STORAGE, STORAGE_CLASS_KEY, VAR_DECL
from leanc.rules.clang_nodes import REFERENCE, UNEVALUATED
from leanc.rules.clang_tree import (
    CASTS,
    COMPOUND_ASSIGNMENT,
    CONSTANT_EXPR,
    ENUM_DECL,
    PARENTHESES,
    IntegerType,
    RefusedCode,
    Wrap,
    children,
    end_offset,
    enumerators_of,
    nodes,
    shown_code,
    source_offset,
    spelled_type,
)

__all__ = ["OUT_OF_RANGE", "float_to_integer_checks"]

FLOAT_TO_INTEGER = "FloatingToIntegral"
STATIC_ASSERTION = "StaticAssertDecl"
Number = int | float
LITERALS = {"FloatingLiteral": float, "IntegerLiteral": int}
FLOAT, DOUBLE = "float", "double"
MANTISSA_BITS = 53
CHECKED_VALUE = "lean_c_value"
OUT_OF_RANGE = "arithmetic overflow on float to integer type conversion (the value does not fit the type, or is not a number)"
IN_PLACE = "`{code}` converts a floating-point value in place, which Lean C cannot check; write `x = x + y` instead of `x += y`"
OUTSIDE = "`{code}` converts a constant that does not fit the integer type, which is undefined"
UNKNOWN = (
    "Lean C cannot tell whether the value of `{code}` fits the integer type: in a static initialiser and in other constants it reads only "
    "numbers, enumerators, conversions to a wider or floating-point type and + - * /, elsewhere only float, double and the integer types; "
    "write an integer constant"
)


def _quotient(left: Number, right: Number) -> Number | None:
    if isinstance(left, float):
        return left / right if right else None
    return left // right if left >= 0 < right else None


OPERATIONS = {"+": operator.add, "-": operator.sub, "*": operator.mul, "/": _quotient}
SIGNS = {"+": operator.pos, "-": operator.neg}


@dataclass(frozen=True)
class _Constants:
    integers: dict[str, IntegerType]
    enumerators: dict[str, int]

    def value(self, node: dict) -> Number | None:
        name, computed = spelled_type(node.get("type")), self.computed(node)
        if computed is None:
            return None
        if name == FLOAT:
            return c_float(computed).value
        if name == DOUBLE:
            return float(computed)
        return computed if name in self.integers and computed in self.integers[name].values else None

    def computed(self, node: dict) -> Number | None:
        if node["kind"] in LITERALS:
            return LITERALS[node["kind"]](node["value"])
        if node["kind"] == REFERENCE:
            return self.enumerators.get(node["referencedDecl"]["id"])
        parts = [self.value(part) for part in children(node)]
        if None in parts or node.get("castKind") == FLOAT_TO_INTEGER:
            return None
        if node["kind"] in CASTS or node["kind"] == PARENTHESES:
            return parts[0]
        operation = {1: SIGNS, 2: OPERATIONS}.get(len(parts), {}).get(node.get("opcode"))
        return None if operation is None else operation(*parts)


def _conversions(root: dict) -> Iterator[tuple[dict, bool]]:
    pending = [(root, True)]
    while pending:
        node, is_constant = pending.pop()
        if node["kind"] == UNEVALUATED:
            continue
        if node["kind"] == FUNCTION_DECL:
            is_constant = False
        elif node["kind"] in (CONSTANT_EXPR, STATIC_ASSERTION) or (node["kind"] == VAR_DECL and node.get(STORAGE_CLASS_KEY) == STATIC_STORAGE):
            is_constant = True
        yield node, is_constant
        pending.extend((child, is_constant) for child in reversed(children(node)))


def _is_floating(described: object) -> bool:
    return any(spelled_type(described).endswith(name) for name in ("float", "double", "_Float16", "__float128"))


def _refusal(why: str, text: str, node: dict) -> RefusedCode:
    return RefusedCode(why.format(code=shown_code(text, node)), source_offset(node))


def _range_test(name: str, kind: IntegerType) -> str:
    low, stop = kind.values.start, kind.values.stop
    above = f"> {low - 1}.0" if low == 0 or kind.bits < MANTISSA_BITS else f">= {low}.0"
    return f"{name} {above} && {name} < {stop}.0"


def float_to_integer_checks(root: dict, text: str, integers: dict[str, IntegerType]) -> tuple[Wrap, ...]:
    enumerators = {constant["id"]: value for node in nodes(root) if node["kind"] == ENUM_DECL for constant, value in enumerators_of(node)}
    constants = _Constants(integers, enumerators)
    checks: list[Wrap] = []
    for node, is_constant in _conversions(root):
        kind = integers.get(spelled_type(node.get("type")))
        if node["kind"] == COMPOUND_ASSIGNMENT and _is_floating(node.get("computeResultType")) and not _is_floating(node.get("type")):
            raise _refusal(IN_PLACE, text, node)
        if node.get("castKind") != FLOAT_TO_INTEGER:
            continue
        [operand] = children(node)
        value = constants.value(operand)
        if kind is None or (value is None and (is_constant or spelled_type(operand.get("type")) not in (FLOAT, DOUBLE))):
            raise _refusal(UNKNOWN, text, node)
        if value is None:
            opening = f"({{ double {CHECKED_VALUE} = ("
            closing = f'); __CPROVER_assert({_range_test(CHECKED_VALUE, kind)}, "{OUT_OF_RANGE}"); {CHECKED_VALUE}; }})'
            checks.append(Wrap(source_offset(operand), end_offset(operand), opening, closing))
        elif not kind.values.start - 1 < value < kind.values.stop:
            raise _refusal(OUTSIDE, text, node)
    if checks and CHECKED_VALUE in text:
        raise RefusedCode(f"the text holds the name {CHECKED_VALUE}, which Lean C uses to check a conversion")
    return tuple(checks)
