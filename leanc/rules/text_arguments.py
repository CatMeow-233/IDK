from __future__ import annotations

from leanc.rules.clang_nodes import CALL
from leanc.rules.clang_tree import INT_BITS, INTEGERS, Wrap, has_source, nodes, spelled_type, typedefs_of
from leanc.rules.variable_arguments import extra_arguments

__all__ = ["promoted_arguments"]


def promoted_arguments(root: dict) -> tuple[Wrap, ...]:
    typedefs = typedefs_of(root)
    given = (argument for node in nodes(root) if node["kind"] == CALL for argument in extra_arguments(node, typedefs))
    kinds = ((argument, INTEGERS.get(spelled_type(argument.get("type")))) for argument in given if has_source(argument))
    return tuple(Wrap.cast(argument, kind) for argument, kind in kinds if kind is not None and kind.bits >= INT_BITS)
