from __future__ import annotations

from leanc.rules.clang_tree import CASTS, MEMBER, PARENTHESES, RefusedCode, children, nodes, shown_code, source_offset
from leanc.rules.harness_assumptions import ASSUME_BUILTINS

__all__ = ["ADDRESS_VALUE", "refuse_address_values"]

CALL = "CallExpr"
REFERENCE = "DeclRefExpr"
LOAD = "LValueToRValue"
PARTS_OF_A_MEMBER_OFFSET = CASTS | {
    "IntegerLiteral", "ConstantExpr", "UnaryExprOrTypeTraitExpr", "UnaryOperator", "BinaryOperator", "ArraySubscriptExpr", MEMBER, PARENTHESES,
}
POINTER_TO_INTEGER = "PointerToIntegral"
ADDRESS_VALUE = (
    "`{code}` uses an address as a number: CBMC gives each object one fixed address, aligned for every type, while the build can give it any "
    "address its type allows (code for an unaligned address is never reached in CBMC); compare or subtract pointers instead, or align an "
    "offset into a buffer whose alignment the harness assumes"
)


def _is_an_assumption(node: dict) -> bool:
    if node["kind"] != CALL:
        return False
    callee = children(node)[0]
    while callee["kind"] != REFERENCE and children(callee):
        callee = children(callee)[0]
    return (callee.get("referencedDecl") or {}).get("name") in ASSUME_BUILTINS


def _is_a_member_offset(address: dict) -> bool:
    return all(node["kind"] in PARTS_OF_A_MEMBER_OFFSET and node.get("castKind") != LOAD for node in nodes(address))


def refuse_address_values(root: dict, text: str) -> None:
    pending = [root]
    while pending:
        node = pending.pop()
        if node.get("castKind") == POINTER_TO_INTEGER and not _is_a_member_offset(node):
            raise RefusedCode(ADDRESS_VALUE.format(code=shown_code(text, node)), source_offset(node))
        if not _is_an_assumption(node):
            pending.extend(reversed(children(node)))
