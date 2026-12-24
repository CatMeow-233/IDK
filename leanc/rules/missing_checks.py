from __future__ import annotations

from collections.abc import Iterator

from leanc.rules.clang_nodes import BINARY_OPERATOR, CALL, LOAD, REFERENCE
from leanc.rules.clang_tree import (
    CASTS, COMPOUND_ASSIGNMENT, PARENTHESES, Wrap, children, end_offset, nodes, source_offset, spelled_type,
)
from leanc.rules.constant_values import EvaluatedCode
from leanc.rules.inserted_checks import CHECKED_VALUE, ZERO_DIVISOR, checked_value

__all__ = ["dropped_operands", "zero_divisor_checks"]

SWITCH, CASE = "SwitchStmt", "CaseStmt"
INTEGER_TO_FLOAT = "IntegralToFloating"
FLOATING_TYPES = ("_Float16", "float", "double", "long double", "__float128")
READS_ONLY = frozenset({LOAD, "NoOp", "BitCast"})
ARGUMENTS_CBMC_DROPS = {"__builtin_prefetch": (0, "const void *"), "__builtin_expect": (1, "long")}


def _inner(node: dict) -> dict:
    while node["kind"] in CASTS or node["kind"] == PARENTHESES:
        [node] = children(node)
    return node


def _is_not_zero(code: EvaluatedCode, node: dict) -> bool:
    return bool(code.value(node))


def _floating_operations(code: EvaluatedCode, opcode: str) -> Iterator[tuple[dict, dict, dict]]:
    for node in code.executed:
        in_place = node["kind"] == COMPOUND_ASSIGNMENT and node["opcode"] == f"{opcode}="
        if in_place or (node["kind"] == BINARY_OPERATOR and node["opcode"] == opcode):
            left, right = children(node)
            if spelled_type(node.get("computeResultType") or node.get("type")) in FLOATING_TYPES:
                yield node, left, right


def zero_divisor_checks(code: EvaluatedCode) -> tuple[Wrap, ...]:
    divisors = [right for _, _, right in _floating_operations(code, "/")]
    return tuple(
        checked_value(divisor, spelled_type(divisor["type"]), f"{CHECKED_VALUE} != 0", ZERO_DIVISOR)
        for divisor in divisors
        if divisor.get("castKind") != INTEGER_TO_FLOAT and not _is_not_zero(code, divisor)
    )


def _is_a_variable(node: dict) -> bool:
    while node["kind"] == PARENTHESES or node.get("castKind") in READS_ONLY:
        [node] = children(node)
    return node["kind"] == REFERENCE


def _outside_inner_switches(node: dict) -> list[dict]:
    return [] if node["kind"] == SWITCH else children(node)


def _dropped(node: dict) -> tuple[dict, str] | None:
    parts = children(node)
    if node["kind"] == SWITCH and not any(part["kind"] == CASE for part in nodes(parts[-1], _outside_inner_switches)):
        return parts[0], spelled_type(parts[0]["type"])
    if node["kind"] == CALL:
        position, type_name = ARGUMENTS_CBMC_DROPS.get((_inner(parts[0]).get("referencedDecl") or {}).get("name"), (0, ""))
        return (parts[1 + position], type_name) if type_name and position + 1 < len(parts) else None
    return None


def dropped_operands(code: EvaluatedCode) -> tuple[Wrap, ...]:
    dropped = (found for found in map(_dropped, code.executed) if found is not None)
    return tuple(
        Wrap(source_offset(operand), end_offset(operand), f"({{ {type_name} {CHECKED_VALUE} = (", f"); {CHECKED_VALUE}; }})")
        for operand, type_name in dropped
        if code.value(operand) is None and not _is_a_variable(operand)
    )
