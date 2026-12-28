from __future__ import annotations

from leanc.rules.clang_tree import Wrap, as_written, children, end_offset, has_source, nodes, source_offset, spelled_type

__all__ = ["null_arms"]

CONDITIONALS = frozenset({"ConditionalOperator", "BinaryConditionalOperator"})
NULL_POINTER, POINTER, ARRAY_END = "NullToPointer", "*", "]"


def _is_the_number_zero(arm: dict) -> bool:
    return arm.get("castKind") == NULL_POINTER and has_source(arm) and not spelled_type(as_written(arm)["type"]).endswith(POINTER)


def _is_an_array(arm: dict) -> bool:
    return spelled_type(as_written(arm)["type"]).endswith(ARRAY_END)


def null_arms(root: dict) -> tuple[Wrap, ...]:
    selections = (children(node) for node in nodes(root) if node["kind"] in CONDITIONALS)
    zeros = (arm for arms in selections if any(map(_is_an_array, arms)) for arm in arms if _is_the_number_zero(arm))
    return tuple(Wrap(source_offset(arm), end_offset(arm), "((void *)(", "))") for arm in zeros)
