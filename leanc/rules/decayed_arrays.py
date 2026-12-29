from __future__ import annotations

from collections.abc import Iterator

from leanc.rules.clang_nodes import ARRAY_DECAY, BINARY_OPERATOR
from leanc.rules.clang_tree import IMPLICIT_CAST, POINTER_CAST, Wrap, children, end_offset, nodes, source_offset, spelled_type

__all__ = ["decayed_arrays"]

CONDITIONAL, WITHOUT_A_MIDDLE, SELECTED_BY_A_CONSTANT = "ConditionalOperator", "BinaryConditionalOperator", "ChooseExpr"
NULL_POINTER, COMMA, ARRAY_END = "NullToPointer", ",", "]"
FIRST_ELEMENT = ("(&*(", "))")


def _around(node: dict, opening: str, closing: str) -> Wrap:
    return Wrap(source_offset(node), end_offset(node), opening, closing)


def _conversion(node: dict) -> str | None:
    return node.get("castKind") if node["kind"] == IMPLICIT_CAST else None


def _converted_arms(arms: list[dict]) -> Iterator[Wrap]:
    conversions = [_conversion(arm) for arm in arms]
    for arm, conversion in zip(arms, conversions, strict=True):
        if conversion == POINTER_CAST:
            yield _around(arm, f"(({arm['type']['qualType']})(", "))")
        elif conversion == ARRAY_DECAY and NULL_POINTER in conversions:
            yield _around(arm, *FIRST_ELEMENT)


def _found(root: dict) -> Iterator[Wrap]:
    for node in nodes(root):
        if node["kind"] in (CONDITIONAL, WITHOUT_A_MIDDLE):
            yield from _converted_arms(children(node)[node["kind"] == CONDITIONAL :])
        elif node["kind"] == BINARY_OPERATOR and node["opcode"] == COMMA:
            yield from (_around(part, *FIRST_ELEMENT) for part in children(node)[1:] if _conversion(part) == ARRAY_DECAY)
        elif node["kind"] == SELECTED_BY_A_CONSTANT:
            yield from (_around(part, *FIRST_ELEMENT) for part in children(node)[1:] if spelled_type(part["type"]).endswith(ARRAY_END))


def decayed_arrays(root: dict) -> tuple[Wrap, ...]:
    return tuple(_found(root))
