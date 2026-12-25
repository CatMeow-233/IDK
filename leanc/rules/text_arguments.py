from __future__ import annotations

from leanc.rules.clang_nodes import CALL, called_function
from leanc.rules.clang_tree import INT_BITS, INTEGERS, Wrap, children, has_source, nodes, spelled_type
from leanc.rules.library_models import FORMAT_ARGUMENT, TEXT_WRITERS

__all__ = ["promoted_arguments"]


def promoted_arguments(root: dict) -> tuple[Wrap, ...]:
    calls = ((called_function(node), children(node)[1:]) for node in nodes(root) if node["kind"] == CALL)
    read = [argument for name, given in calls if name in TEXT_WRITERS for argument in given[FORMAT_ARGUMENT[name] + 1 :]]
    kinds = [(argument, INTEGERS.get(spelled_type(argument.get("type")))) for argument in read if has_source(argument)]
    return tuple(Wrap.cast(argument, kind) for argument, kind in kinds if kind is not None and kind.bits >= INT_BITS)
