from __future__ import annotations

import re

from leanc.lang.clang_ast import FUNCTION_BODY_KIND, FUNCTION_DECL
from leanc.rules.clang_nodes import inner
from leanc.rules.clang_tree import Wrap, source_offset
from leanc.rules.inserted_checks import MISSING_RETURN
from leanc.rules.member_arrays import ElementKinds

__all__ = ["missing_returns"]

ENTRY_POINT, RETURN, NO_VALUE = "main", "ReturnStmt", "void"
_RETURNED_TYPE_RE = re.compile(r"(?P<type>.*?) \((?!\*)")


def _returns_a_value(function: dict, types: ElementKinds) -> bool:
    returned = _RETURNED_TYPE_RE.match(function["type"]["qualType"])
    return returned is None or types.written_out(returned["type"]) != NO_VALUE


def missing_returns(root: dict, types: ElementKinds) -> tuple[Wrap, ...]:
    functions = [node for node in inner(root) if node["kind"] == FUNCTION_DECL and node["name"] != ENTRY_POINT]
    bodies = [part for node in functions if _returns_a_value(node, types) for part in inner(node) if part["kind"] == FUNCTION_BODY_KIND]
    ends = [source_offset(body, "end") for body in bodies if not inner(body) or inner(body)[-1]["kind"] != RETURN]
    return tuple(Wrap(end, end, f'__CPROVER_assert(0, "{MISSING_RETURN}"); ', "") for end in ends)
