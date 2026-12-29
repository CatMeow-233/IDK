from __future__ import annotations

import re

from leanc.lang.clang_ast import FUNCTION_BODY_KIND, FUNCTION_DECL
from leanc.rules.clang_nodes import inner
from leanc.rules.clang_tree import Wrap, source_offset
from leanc.rules.inserted_checks import MISSING_RETURN
from leanc.rules.member_arrays import ElementKinds
from leanc.rules.skipped_variables import LABELS

__all__ = ["missing_returns"]

ENTRY_POINT, NO_VALUE = "main", "void"
RETURN, CONDITIONAL, HOLDS_A_LAST_STATEMENT = "ReturnStmt", "IfStmt", LABELS | {FUNCTION_BODY_KIND}
CONDITION_AND_BOTH_ARMS = 3
_RETURNED_TYPE_RE = re.compile(r"(?P<type>.*?) \((?!\*)")


def _returns_a_value(function: dict, types: ElementKinds) -> bool:
    returned = _RETURNED_TYPE_RE.match(function["type"]["qualType"])
    return returned is None or types.written_out(returned["type"]) != NO_VALUE


def _always_returns(statement: dict) -> bool:
    parts = inner(statement)
    if statement["kind"] == CONDITIONAL:
        return len(parts) >= CONDITION_AND_BOTH_ARMS and all(map(_always_returns, parts[-2:]))
    if statement["kind"] in HOLDS_A_LAST_STATEMENT:
        return bool(parts) and _always_returns(parts[-1])
    return statement["kind"] == RETURN


def missing_returns(root: dict, types: ElementKinds) -> tuple[Wrap, ...]:
    functions = [node for node in inner(root) if node["kind"] == FUNCTION_DECL and node["name"] != ENTRY_POINT]
    bodies = [part for node in functions if _returns_a_value(node, types) for part in inner(node) if part["kind"] == FUNCTION_BODY_KIND]
    ends = [source_offset(body, "end") for body in bodies if not _always_returns(body)]
    return tuple(Wrap(end, end, f'__CPROVER_assert(0, "{MISSING_RETURN}"); ', "") for end in ends)
