from __future__ import annotations

import re
from collections.abc import Iterator

from leanc.rules.clang_nodes import ARRAY_DECAY, BINARY_OPERATOR
from leanc.rules.clang_tree import IMPLICIT_CAST, POINTER_CAST, Wrap, children, end_offset, nodes, source_offset, spelled_type

__all__ = ["decayed_arrays"]

CONDITIONAL, WITHOUT_A_MIDDLE, SELECTED_BY_A_CONSTANT = "ConditionalOperator", "BinaryConditionalOperator", "ChooseExpr"
NULL_POINTER, COMMA, ARRAY_END = "NullToPointer", ",", "]"
_NAME_OF_A_TYPE_RE = re.compile(r"(?:[\w\s*]|\(\*\)|\[\d+\])+")


def _around(node: dict, opening: str, closing: str) -> Wrap:
    return Wrap(source_offset(node), end_offset(node), opening, closing)


def _first_element(array: dict) -> Wrap:
    return _around(array, "(&*(", "))")


def _conversion(node: dict) -> str | None:
    return node.get("castKind") if node["kind"] == IMPLICIT_CAST else None


def _written_out(converted: dict) -> Wrap:
    name = converted["type"]["qualType"]
    if _conversion(converted) == ARRAY_DECAY and _NAME_OF_A_TYPE_RE.fullmatch(name) is None:
        return _first_element(converted)
    return _around(converted, f"(({name})(", "))")


def _found(root: dict) -> Iterator[Wrap]:
    for node in nodes(root):
        parts = children(node)
        if node["kind"] in (CONDITIONAL, WITHOUT_A_MIDDLE):
            arms = parts[node["kind"] == CONDITIONAL :]
            misread = (POINTER_CAST, ARRAY_DECAY) if NULL_POINTER in map(_conversion, arms) else (POINTER_CAST,)
            yield from (_written_out(arm) for arm in arms if _conversion(arm) in misread)
        elif node["kind"] == BINARY_OPERATOR and node["opcode"] == COMMA and _conversion(parts[1]) == ARRAY_DECAY:
            yield _written_out(parts[1])
        elif node["kind"] == SELECTED_BY_A_CONSTANT:
            yield from (_first_element(part) for part in parts[1:] if spelled_type(part["type"]).endswith(ARRAY_END))


def decayed_arrays(root: dict) -> tuple[Wrap, ...]:
    return tuple(_found(root))
