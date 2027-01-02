from __future__ import annotations

import re
from collections.abc import Iterator

from leanc.lang.clang_ast import STATIC_STORAGE, STORAGE_CLASS_KEY, VAR_DECL
from leanc.rules.clang_nodes import LOAD
from leanc.rules.clang_tree import (
    ATTRIBUTE_SUFFIX, CONSTANT_EXPR, INITIALISER_LIST, PARENTHESES, Wrap, children, end_offset, has_source, nodes, source_offset,
)
from leanc.rules.inserted_checks import instead_of
from leanc.rules.memory_places import COMPOUND_LITERAL, QUALIFIER_CAST

__all__ = ["static_literals"]

KEEPS_THE_LITERAL = frozenset({LOAD, QUALIFIER_CAST})
_TYPE_BEFORE_THE_LIST_RE, _BEHIND_THE_LIST_RE = re.compile(r"[\s(]*\([\w\s$\[\]]+\)\s*"), re.compile(r"[\s)]*")


def _values(initialiser: dict) -> Iterator[tuple[dict, dict]]:
    pending = [(initialiser, initialiser)]
    while pending:
        node, outermost = pending.pop()
        if node["kind"] == INITIALISER_LIST:
            pending.extend((part, part) for part in children(node))
        elif node["kind"] == COMPOUND_LITERAL:
            [values] = children(node)
            yield outermost, values
            pending.append((values, values))
        elif node["kind"] in (PARENTHESES, CONSTANT_EXPR) or node.get("castKind") in KEEPS_THE_LITERAL:
            pending.extend((part, outermost) for part in children(node))


def _static_objects(root: dict) -> Iterator[dict]:
    outside_functions = {id(node) for node in children(root)}
    declared = (node for node in nodes(root) if node["kind"] == VAR_DECL and node.get("init"))
    return (node for node in declared if id(node) in outside_functions or node.get(STORAGE_CLASS_KEY) == STATIC_STORAGE)


def static_literals(root: dict, text: str) -> tuple[Wrap, ...]:
    data = text.encode("utf-8")
    left_out: list[Wrap] = []
    for declared in _static_objects(root):
        initialisers = (part for part in children(declared) if not part["kind"].endswith(ATTRIBUTE_SUFFIX))
        for literal, values in (found for initialiser in initialisers for found in _values(initialiser)):
            if not has_source(values) or values["kind"] != INITIALISER_LIST:
                continue
            before = source_offset(literal), source_offset(values)
            behind = end_offset(values), end_offset(literal)
            is_plain = _TYPE_BEFORE_THE_LIST_RE.fullmatch(data[slice(*before)].decode("utf-8")) and _BEHIND_THE_LIST_RE.fullmatch(data[slice(*behind)].decode("utf-8"))
            if is_plain:
                left_out += [instead_of(*place) for place in (before, behind) if place[0] < place[1]]
    return tuple(left_out)
