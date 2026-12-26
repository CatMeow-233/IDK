from __future__ import annotations

from leanc.rules.clang_nodes import CALL, COMPOUND_ASSIGNMENT, LOAD, STEPS, called_function
from leanc.rules.clang_tree import CASTS, MEMBER, PARENTHESES, RefusedCode, children, nodes, shown_code, source_offset
from leanc.rules.harness_assumptions import ASSUME_BUILTINS

__all__ = ["ADDRESS_VALUE", "POINTER_TO_INTEGER", "is_a_member_offset", "refuse_address_values"]

PARTS_OF_A_MEMBER_OFFSET = CASTS | {
    "IntegerLiteral", "ConstantExpr", "UnaryExprOrTypeTraitExpr", "UnaryOperator", "BinaryOperator", "ArraySubscriptExpr", MEMBER, PARENTHESES,
}
CODE_WITH_EFFECTS = (CALL, COMPOUND_ASSIGNMENT, "StmtExpr")
CHANGES = frozenset({"=", *STEPS})
POINTER_TO_INTEGER = "PointerToIntegral"
ADDRESS_VALUE = (
    "`{code}` uses an address as a number: CBMC gives each object one fixed address, aligned for every type, while the build can give it any "
    "address its type allows (code for an unaligned address is never reached in CBMC); compare or subtract pointers into one object, tell "
    "whether two buffers overlap with == in a loop over one of them, or align an offset into a buffer whose alignment the harness assumes"
)


def _is_an_assumption(node: dict) -> bool:
    return node["kind"] == CALL and called_function(node) in ASSUME_BUILTINS and not any(map(_passes_a_value_on, children(node)[1:]))


def _passes_a_value_on(condition: dict) -> bool:
    return any(node["kind"] in CODE_WITH_EFFECTS or node.get("opcode") in CHANGES for node in nodes(condition))


def is_a_member_offset(address: dict) -> bool:
    return all(node["kind"] in PARTS_OF_A_MEMBER_OFFSET and node.get("castKind") != LOAD for node in nodes(address))


def refuse_address_values(root: dict, text: str) -> None:
    pending = [root]
    while pending:
        node = pending.pop()
        if node.get("castKind") == POINTER_TO_INTEGER and not is_a_member_offset(node):
            raise RefusedCode(ADDRESS_VALUE.format(code=shown_code(text, node)), source_offset(node))
        if not _is_an_assumption(node):
            pending.extend(reversed(children(node)))
