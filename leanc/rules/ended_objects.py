from __future__ import annotations

import re

from leanc.lang.clang_ast import FUNCTION_BODY_KIND, FUNCTION_DECL, VAR_DECL
from leanc.rules.clang_nodes import inner, is_automatic, nodes, taken_addresses
from leanc.rules.object_lifetimes import COMPOUND_LITERAL, DECLARATION
from leanc.rules.parameter_copies import object_of
from leanc.rules.skipped_variables import keeps_a_literal

__all__ = ["objects_that_change_unseen"]

_CHANGES_AN_OBJECT_RE = re.compile(r"\b__CPROVER_(?!assert\b|assume\b)\w+(?=\s*\()")


def _ends_inside(function: dict, body: dict) -> set[str]:
    until_the_end = {variable["id"] for statement in inner(body) if statement["kind"] == DECLARATION for variable in inner(statement)}
    pointed_to = {object_of(inner(address)[0]) for address in taken_addresses(function)} - until_the_end
    ends = {node["name"] for node in nodes(body) if node["kind"] == VAR_DECL and is_automatic(node) and node["id"] in pointed_to}
    return ends | ({COMPOUND_LITERAL} if keeps_a_literal(body) else set())


def objects_that_change_unseen(root: dict, text: str) -> frozenset[str]:
    functions = [node for node in inner(root) if node["kind"] == FUNCTION_DECL]
    bodies = [(function, part) for function in functions for part in inner(function) if part["kind"] == FUNCTION_BODY_KIND]
    return frozenset(_CHANGES_AN_OBJECT_RE.findall(text)).union(*(_ends_inside(function, body) for function, body in bodies))
