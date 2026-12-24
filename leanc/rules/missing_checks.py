from __future__ import annotations

import math
from collections.abc import Iterator

from leanc.rules.clang_nodes import BINARY_OPERATOR, CALL, LOAD, REFERENCE, UNARY_OPERATOR
from leanc.rules.clang_tree import (
    CASTS, COMPOUND_ASSIGNMENT, PARENTHESES, Wrap, children, end_offset, nodes, source_offset, spelled_type,
    without_parentheses,
)
from leanc.rules.constant_values import FLOATING_TYPES, EvaluatedCode
from leanc.rules.inserted_checks import BEYOND_THE_FLOAT, CHECKED_VALUE, LEFT_VALUE, NOT_A_NUMBER, RIGHT_VALUE, ZERO_DIVISOR, checked_value

__all__ = [
    "COMPUTED_OFFSET",
    "MULTIPLIED_IN_PLACE",
    "NARROWED_IN_PLACE",
    "dropped_operands",
    "narrowing_checks",
    "product_checks",
    "unsigned_negations",
    "zero_divisor_checks",
]

SWITCH, CASE = "SwitchStmt", "CaseStmt"
OFFSET = "OffsetOfExpr"
FLOATING_CAST = "FloatingCast"
INTEGER_TO_FLOAT = "IntegralToFloating"
READS_ONLY = frozenset({LOAD, "NoOp", "BitCast", "ToVoid"})
RETURN, VOID = "ReturnStmt", "void"
ARGUMENTS_CBMC_DROPS = {"__builtin_prefetch": (0, "const void *"), "__builtin_expect": (1, "long")}
MULTIPLIED_IN_PLACE = "CBMC does not report every NaN that `{code}` makes (0 times infinity); write `x = x * y` instead of `x *= y`"
NARROWED_IN_PLACE = (
    "CBMC does not report that the result of `{code}` leaves the range of the narrower floating-point type; write `x = x + y` instead of "
    "`x += y`"
)
COMPUTED_OFFSET = (
    "CBMC rewrites a subtraction in the index of `{code}` into a negation and does not report that it wraps around (check unsigned-overflow "
    "of the spec); compute the offset from the offset of the first element"
)


def _inner(node: dict) -> dict:
    while node["kind"] in CASTS or node["kind"] == PARENTHESES:
        [node] = children(node)
    return node


def _is_finite(code: EvaluatedCode, node: dict) -> bool:
    node = without_parentheses(node)
    if node.get("castKind") == INTEGER_TO_FLOAT:
        return True
    value = code.value(node)
    return value is not None and math.isfinite(value)


def _is_not_zero(code: EvaluatedCode, node: dict) -> bool:
    return bool(code.value(node))


def _floating_operations(code: EvaluatedCode, opcode: str) -> Iterator[tuple[dict, dict, dict]]:
    for node in code.executed:
        in_place = node["kind"] == COMPOUND_ASSIGNMENT and node["opcode"] == f"{opcode}="
        if in_place or (node["kind"] == BINARY_OPERATOR and node["opcode"] == opcode):
            left, right = children(node)
            if spelled_type(node.get("computeResultType") or node.get("type")) in FLOATING_TYPES:
                yield node, left, right


def unsigned_negations(code: EvaluatedCode) -> tuple[Wrap, ...]:
    for node in code.executed:
        if node["kind"] == OFFSET and any(code.value(index) is None for index in children(node)):
            raise code.refusal(COMPUTED_OFFSET, node)
    negated = (node for node in code.executed if node["kind"] == UNARY_OPERATOR and node.get("opcode") == "-")
    typed = ((node, code.integers.get(spelled_type(node.get("type")))) for node in negated)
    return tuple(
        Wrap(source_offset(node), end_offset(node), f"(({kind.name})0 ", ")") for node, kind in typed if kind is not None and not kind.signed
    )


def zero_divisor_checks(code: EvaluatedCode) -> tuple[Wrap, ...]:
    divisors = [right for _, _, right in _floating_operations(code, "/")]
    return tuple(
        checked_value(divisor, spelled_type(divisor["type"]), f"{CHECKED_VALUE} != 0", ZERO_DIVISOR)
        for divisor in divisors
        if divisor.get("castKind") != INTEGER_TO_FLOAT and not _is_not_zero(code, divisor)
    )


def product_checks(code: EvaluatedCode) -> tuple[Wrap, ...]:
    checks: list[Wrap] = []
    for node, left, right in _floating_operations(code, "*"):
        if _is_finite(code, right) or _is_not_zero(code, left):
            continue
        if node["kind"] == COMPOUND_ASSIGNMENT:
            raise code.refusal(MULTIPLIED_IN_PLACE, node)
        type_name = spelled_type(node["type"])
        product = f"), {RIGHT_VALUE}, {CHECKED_VALUE} = {LEFT_VALUE}"
        assertion = f"__CPROVER_assert({LEFT_VALUE} != 0 || !__builtin_isinf({RIGHT_VALUE}), \"{NOT_A_NUMBER}\")"
        checks += [
            Wrap(source_offset(left), end_offset(left), f"({{ {type_name} {LEFT_VALUE} = (", product),
            Wrap(source_offset(right), end_offset(right), f"({RIGHT_VALUE} = (", f")); {assertion}; {CHECKED_VALUE}; }})"),
        ]
    return tuple(checks)


def _is_narrower(target: object, source: object) -> bool:
    names = (spelled_type(target), spelled_type(source))
    return all(name in FLOATING_TYPES for name in names) and FLOATING_TYPES.index(names[0]) < FLOATING_TYPES.index(names[1])


def narrowing_checks(code: EvaluatedCode) -> tuple[Wrap, ...]:
    checks: list[Wrap] = []
    for node in code.executed:
        if node["kind"] == COMPOUND_ASSIGNMENT and _is_narrower(node.get("type"), node.get("computeResultType")):
            raise code.refusal(NARROWED_IN_PLACE, node)
        if node.get("castKind") == FLOATING_CAST and _is_narrower(node.get("type"), children(node)[0].get("type")):
            [operand] = children(node)
            if not _is_finite(code, node):
                fits = f"__builtin_isinf({CHECKED_VALUE}) || !__builtin_isinf(({spelled_type(node['type'])}){CHECKED_VALUE})"
                checks.append(checked_value(operand, spelled_type(operand["type"]), fits, BEYOND_THE_FLOAT))
    return tuple(checks)


def _is_a_variable(node: dict) -> bool:
    while node["kind"] == PARENTHESES or node.get("castKind") in READS_ONLY:
        [node] = children(node)
    return node["kind"] == REFERENCE


def _outside_inner_switches(node: dict) -> list[dict]:
    return [] if node["kind"] == SWITCH else children(node)


def _dropped(node: dict) -> tuple[dict, str] | None:
    parts = children(node)
    if node["kind"] == RETURN and parts and spelled_type(parts[0]["type"]) == VOID and _inner(parts[0])["kind"] != CALL:
        return parts[0], VOID
    if node["kind"] == SWITCH and not any(part["kind"] == CASE for part in nodes(parts[-1], _outside_inner_switches)):
        return parts[0], spelled_type(parts[0]["type"])
    if node["kind"] == CALL:
        position, type_name = ARGUMENTS_CBMC_DROPS.get((_inner(parts[0]).get("referencedDecl") or {}).get("name"), (0, ""))
        return (parts[1 + position], type_name) if type_name and position + 1 < len(parts) else None
    return None


def _evaluated_first(operand: dict, type_name: str) -> Wrap:
    if type_name == VOID:
        return Wrap(source_offset(operand), end_offset(operand), "({ ", "; })")
    return Wrap(source_offset(operand), end_offset(operand), f"({{ {type_name} {CHECKED_VALUE} = (", f"); {CHECKED_VALUE}; }})")


def dropped_operands(code: EvaluatedCode) -> tuple[Wrap, ...]:
    dropped = (found for found in map(_dropped, code.executed) if found is not None)
    return tuple(
        _evaluated_first(operand, type_name)
        for operand, type_name in dropped
        if code.value(_inner(operand)) is None and not _is_a_variable(operand)
    )
