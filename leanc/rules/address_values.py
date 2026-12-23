from __future__ import annotations

import re

from leanc.rules.clang_tree import RefusedCode, children, shown_code, source_offset
from leanc.rules.harness_assumptions import ASSUME_BUILTINS

__all__ = ["ADDRESS_VALUE", "may_use_an_address_as_a_number", "refuse_address_values"]

CALL = "CallExpr"
REFERENCE = "DeclRefExpr"
POINTER_TO_INTEGER = "PointerToIntegral"
ADDRESS_VALUE = (
    "`{code}` uses an address as a number: CBMC gives each object one fixed address, aligned for every type, while the build can give it any "
    "address its type allows (code for an unaligned address is never reached in CBMC); compare or subtract pointers instead"
)
_WORDS = r"[A-Za-z_$][\w$]*"
_INTEGER_CAST_RE = re.compile(
    rf"(?:[^\w$\s)]|(?<![\w$])(?:return|case|else|do))\s*\(\s*(?!(?:void|float|double)\s*\)){_WORDS}(?:\s+{_WORDS})*\s*\)\s*(?!sizeof|\d)[\w$(&*]"
)


def may_use_an_address_as_a_number(code: str) -> bool:
    return _INTEGER_CAST_RE.search(code) is not None


def _is_an_assumption(node: dict) -> bool:
    if node["kind"] != CALL:
        return False
    callee = children(node)[0]
    while callee["kind"] != REFERENCE and children(callee):
        callee = children(callee)[0]
    return (callee.get("referencedDecl") or {}).get("name") in ASSUME_BUILTINS


def refuse_address_values(root: dict, text: str) -> None:
    pending = [root]
    while pending:
        node = pending.pop()
        if node.get("castKind") == POINTER_TO_INTEGER:
            raise RefusedCode(ADDRESS_VALUE.format(code=shown_code(text, node)), source_offset(node))
        if not _is_an_assumption(node):
            pending.extend(reversed(children(node)))
