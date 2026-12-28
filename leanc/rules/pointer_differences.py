from __future__ import annotations

from collections.abc import Iterator

from leanc.rules.clang_nodes import ARRAY_DECAY, BINARY_OPERATOR, evaluated_nodes, inner, nodes
from leanc.rules.clang_tree import Wrap, end_offset, source_offset
from leanc.rules.inserted_checks import INSERTED_PREFIX, taken_out
from leanc.rules.object_lifetimes import COMPOUND_LITERAL
from leanc.rules.pointer_checks import points_to_data

__all__ = ["FROM", "HIGH", "LOW", "TO", "pointer_differences"]

FROM, TO, LOW, HIGH, IS_NEGATIVE, DISTANCE = (f"{INSERTED_PREFIX}{name}" for name in ("minuend", "subtrahend", "low", "high", "is_negative", "distance"))
DECLARED = "__auto_type"
IS_LOWER = f"__CPROVER_same_object({FROM}, {TO}) && __CPROVER_POINTER_OFFSET({FROM}) < __CPROVER_POINTER_OFFSET({TO})"
BY_THE_SMALLER_PLACE = (
    f"; _Bool {IS_NEGATIVE} = {IS_LOWER}; {DECLARED} {LOW} = {IS_NEGATIVE} ? {FROM} : {TO}; "
    f"{DECLARED} {HIGH} = {IS_NEGATIVE} ? {TO} : {FROM}; long {DISTANCE} = {HIGH} - {LOW}; "
    f"{IS_NEGATIVE} ? -{DISTANCE} : {DISTANCE}; }})"
)


def _is_a_difference(node: dict) -> bool:
    return node["kind"] == BINARY_OPERATOR and node["opcode"] == "-" and all(map(points_to_data, inner(node)))


def _held(operand: dict, opening: str, closing: str) -> Wrap:
    pointer = " + 0" if operand.get("castKind") == ARRAY_DECAY else ""
    return Wrap(source_offset(operand), end_offset(operand), f"{opening}(", f"{pointer}){closing}")


def _differences(root: dict) -> Iterator[dict]:
    return (node for node, is_constant in evaluated_nodes(root) if not is_constant and _is_a_difference(node))


def pointer_differences(root: dict, text: str) -> tuple[Wrap, ...]:
    code, wraps = text.encode("utf-8"), []
    for node in _differences(root):
        first, second = inner(node)
        minus = taken_out(code, end_offset(first), source_offset(second), "-")
        if minus is None or any(part["kind"] == COMPOUND_LITERAL for part in nodes(node)):
            continue
        wraps += [_held(first, f"({{ {DECLARED} {FROM} = ", f"; {DECLARED} {TO} = "), minus, _held(second, "", BY_THE_SMALLER_PLACE)]
    return tuple(wraps)
