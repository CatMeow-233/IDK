from __future__ import annotations

from collections.abc import Iterator

from leanc.lang.clang_ast import FUNCTION_BODY_KIND, INNER_KEY, KIND_KEY
from leanc.rules.clang_nodes import BINARY_OPERATOR, CALL, COMPOUND_ASSIGNMENT, STEPS, UNARY_OPERATOR, Unit, inner

__all__ = ["DROPPED_CHECK", "dropped_checks"]

DROPPED_CHECK = (
    "Frama-C leaves out an expression whose value nobody uses, and with it the check for a division by zero, an overflow or an invalid "
    "shift in it; delete the expression, or store its value in a variable"
)
IF, FOR, STATEMENT_EXPRESSION = "IfStmt", "ForStmt", "StmtExpr"
FOR_PARTS_WITHOUT_A_USE = (0, 3, 4)
DO, ATTRIBUTED, NOTHING = "DoStmt", "AttributedStmt", "NullStmt"
LAST_PART_IS_A_STATEMENT = frozenset({"WhileStmt", "SwitchStmt", "LabelStmt", "CaseStmt", "DefaultStmt", ATTRIBUTED})
LEFT_OUT_WITH_THEIR_PARTS = frozenset({IF, DO, ATTRIBUTED})
ATTRIBUTE_SUFFIX = "Attr"
EXPRESSION_KINDS = ("Expr", "Operator", "Literal")
TO_VOID, FLOAT_TO_INTEGER = "ToVoid", "FloatingToIntegral"
ASSIGNMENT, COMMA, MINUS = "=", ",", "-"
CHECKED_OPERATORS = frozenset({"+", "-", "*", "/", "%", "<<", ">>"})


def _is_an_expression(node: dict) -> bool:
    return node.get(KIND_KEY, "").endswith(EXPRESSION_KINDS)


def _changes_something(node: dict) -> bool:
    kind = node[KIND_KEY]
    return kind in (CALL, COMPOUND_ASSIGNMENT) or node.get("opcode") in STEPS or (kind == BINARY_OPERATOR and node["opcode"] == ASSIGNMENT)


def _holds_a_check(expression: dict) -> bool:
    kind = expression[KIND_KEY]
    if _changes_something(expression):
        return False
    if kind == STATEMENT_EXPRESSION:
        *_, value = inner(inner(expression)[0]) or [expression]
        return value is not expression and _is_an_expression(value) and _holds_a_check(value)
    return (
        (kind == BINARY_OPERATOR and expression["opcode"] in CHECKED_OPERATORS)
        or (kind == UNARY_OPERATOR and expression["opcode"] == MINUS)
        or expression.get("castKind") == FLOAT_TO_INTEGER
        or any(map(_holds_a_check, inner(expression)))
    )


def _does_nothing(statement: dict) -> bool:
    kind = statement[KIND_KEY]
    if kind in LEFT_OUT_WITH_THEIR_PARTS or _is_an_expression(statement):
        return not _changes_something(statement) and all(map(_does_nothing, inner(statement)))
    return kind == NOTHING or kind.endswith(ATTRIBUTE_SUFFIX)


def _parts_without_a_use(node: dict, gives_a_value: bool) -> list[dict]:
    kind, parts = node[KIND_KEY], inner(node)
    if kind == FUNCTION_BODY_KIND:
        return parts[:-1] if gives_a_value else parts
    if kind == IF:
        condition, *branches = parts
        return parts if all(map(_does_nothing, branches)) else branches
    if kind == FOR:
        return [node[INNER_KEY][index] for index in FOR_PARTS_WITHOUT_A_USE]
    if kind == DO or node.get("castKind") == TO_VOID or (kind == BINARY_OPERATOR and node["opcode"] == COMMA):
        return parts[:1]
    return parts[-1:] if kind in LAST_PART_IS_A_STATEMENT else []


def dropped_checks(unit: Unit) -> Iterator[dict]:
    values: set[int] = set()
    for node in unit.nodes():
        if node[KIND_KEY] == STATEMENT_EXPRESSION:
            values |= {id(part) for part in inner(node)}
        for part in _parts_without_a_use(node, id(node) in values):
            if _is_an_expression(part) and _holds_a_check(part):
                yield part
