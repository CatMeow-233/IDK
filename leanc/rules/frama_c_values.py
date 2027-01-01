from __future__ import annotations

from leanc.lang.clang_ast import FUNCTION_BODY_KIND, KIND_KEY, VAR_DECL
from leanc.rules.clang_nodes import (
    BINARY_OPERATOR, CALL, PARAMETER_DECL, PARENTHESES, REFERENCE, UNARY_OPERATOR, called_function, inner,
)

__all__ = [
    "CONDITIONAL",
    "SHORT_CONDITIONAL",
    "STATEMENT_EXPRESSION",
    "calls_a_function",
    "chooses_a_part",
    "is_a_sequence",
    "is_an_expression",
    "may_be_constant",
    "parts_taken_as_the_value",
    "value_of_the_block",
]

CONDITIONAL, SHORT_CONDITIONAL = "ConditionalOperator", "BinaryConditionalOperator"
CONDITIONALS = frozenset({CONDITIONAL, SHORT_CONDITIONAL})
STATEMENT_EXPRESSION, TYPE_SELECTION = "StmtExpr", "GenericSelectionExpr"
COMMA, PLUS, EXTENSION = ",", "+", "__extension__"
LOGICAL_OPERATORS = frozenset({"&&", "||"})
VALUE_IS_ONE_OF_THE_PARTS = CONDITIONALS | {TYPE_SELECTION, STATEMENT_EXPRESSION, FUNCTION_BODY_KIND}
BUILTIN_PREFIX = "__builtin_"
EXPRESSION_CATEGORY = "valueCategory"


def is_an_expression(node: dict) -> bool:
    return EXPRESSION_CATEGORY in node


def is_a_sequence(node: dict) -> bool:
    return node[KIND_KEY] == BINARY_OPERATOR and node["opcode"] == COMMA


def chooses_a_part(node: dict) -> bool:
    return node[KIND_KEY] in CONDITIONALS or node.get("opcode") in LOGICAL_OPERATORS


def calls_a_function(node: dict) -> bool:
    return node[KIND_KEY] == CALL and not (called_function(node) or "").startswith(BUILTIN_PREFIX)


def value_of_the_block(statement_expression: dict) -> list[dict]:
    [block] = inner(statement_expression)
    return [part for part in inner(block)[-1:] if is_an_expression(part)]


def may_be_constant(expression: dict) -> bool:
    kind, parts = expression[KIND_KEY], inner(expression)
    if kind == CALL:
        return not calls_a_function(expression)
    if kind == REFERENCE:
        return expression["referencedDecl"].get(KIND_KEY) not in (VAR_DECL, PARAMETER_DECL)
    if is_a_sequence(expression):
        return may_be_constant(parts[-1])
    judge = any if kind in VALUE_IS_ONE_OF_THE_PARTS or chooses_a_part(expression) else all
    return judge(map(may_be_constant, parts))


def parts_taken_as_the_value(expression: dict) -> list[dict]:
    kind, parts = expression[KIND_KEY], inner(expression)
    if is_a_sequence(expression):
        return parts[-1:]
    if kind == STATEMENT_EXPRESSION:
        return value_of_the_block(expression)
    if chooses_a_part(expression):
        return parts if may_be_constant(parts[0]) else []
    is_dropped = kind in (PARENTHESES, TYPE_SELECTION) or (kind == UNARY_OPERATOR and expression["opcode"] in (PLUS, EXTENSION))
    return parts if is_dropped else []
