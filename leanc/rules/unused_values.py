from __future__ import annotations

from collections.abc import Iterator

from leanc.lang.clang_ast import FUNCTION_BODY_KIND, INNER_KEY, KIND_KEY
from leanc.rules.clang_nodes import (
    ADDRESS_OF, BINARY_OPERATOR, CALL, COMPOUND_ASSIGNMENT, DEREFERENCE, LOAD, PARENTHESES, STEPS, SUBSCRIPT, UNARY_OPERATOR, Unit, inner,
    without_parentheses,
)
from leanc.rules.clang_tree import CONSTANT_EXPR, EXTENSION
from leanc.rules.constant_values import FLOAT_TO_INTEGER

__all__ = ["expressions_that_frama_c_drops"]

COMMA, NEGATION = ",", "-"
IF, FOR, STATEMENT_EXPRESSION, CONDITIONAL, EMPTY = "IfStmt", "ForStmt", "StmtExpr", "ConditionalOperator", "NullStmt"
CONDITION_AT = {IF: 0, "WhileStmt": 0, "SwitchStmt": 0, "DoStmt": 1, FOR: 2}
HOLD_STATEMENTS = CONDITION_AT.keys() | {FUNCTION_BODY_KIND, "LabelStmt", "CaseStmt", "DefaultStmt"}
KEEP_THE_EXPRESSION = frozenset({LOAD, "NoOp", "ToVoid"})
ARITHMETIC = frozenset({"+", "-", "*", "/", "%", "<<", ">>"})
EVALUATED_KINDS = frozenset({CALL, COMPOUND_ASSIGNMENT, CONSTANT_EXPR})
EVALUATED_OPERATORS = frozenset({"=", "&&", "||", *STEPS})


def _is_an_expression(node: dict) -> bool:
    return "valueCategory" in node


def _is_evaluated(node: dict) -> bool:
    return node[KIND_KEY] in EVALUATED_KINDS or node.get("opcode") in EVALUATED_OPERATORS


def _is_an_element_address(node: dict) -> bool:
    is_an_address = node[KIND_KEY] == UNARY_OPERATOR and node.get("opcode") == ADDRESS_OF
    return is_an_address and without_parentheses(*inner(node))[KIND_KEY] == SUBSCRIPT


def _can_fail(node: dict) -> bool:
    opcode = node.get("opcode")
    is_arithmetic = opcode in ARITHMETIC if node[KIND_KEY] == BINARY_OPERATOR else opcode == NEGATION
    return is_arithmetic or node.get("castKind") == FLOAT_TO_INTEGER or _is_an_element_address(node)


def _reads_memory(node: dict) -> bool:
    is_a_dereference = node[KIND_KEY] == UNARY_OPERATOR and node.get("opcode") == DEREFERENCE
    return node[KIND_KEY] == SUBSCRIPT or is_a_dereference or bool(node.get("isArrow"))


def _last_expression(statement_expression: dict) -> list[dict]:
    [block] = inner(statement_expression)
    return [part for part in inner(block)[-1:] if _is_an_expression(part)]


def _parts(expression: dict) -> list[dict]:
    found, pending = [], [expression]
    while pending:
        node = pending.pop()
        found.append(node)
        if _is_an_element_address(node):
            pending += inner(without_parentheses(*inner(node)))
        elif node[KIND_KEY] == STATEMENT_EXPRESSION:
            pending += _last_expression(node)
        elif not _is_evaluated(node):
            pending += inner(node)
    return found


def _does_nothing(statement: dict) -> bool:
    if statement[KIND_KEY] == EMPTY:
        return True
    return _is_an_expression(statement) and not any(_is_evaluated(part) or _reads_memory(part) for part in _parts(statement))


def _unused_arms(conditional: dict) -> list[dict]:
    condition, *arms = inner(conditional)
    return [condition, *arms] if all(map(_does_nothing, arms)) else arms


def _loses_an_error(unused: dict, stands_in_a_for: bool) -> bool:
    while unused[KIND_KEY] == PARENTHESES or unused.get("castKind") in KEEP_THE_EXPRESSION or unused.get("opcode") == EXTENSION:
        [unused] = inner(unused)
    smaller = {STATEMENT_EXPRESSION: _last_expression, CONDITIONAL: _unused_arms}.get(unused[KIND_KEY])
    if smaller is not None or unused.get("opcode") == COMMA:
        return any(_loses_an_error(part, stands_in_a_for) for part in (smaller(unused) if smaller else inner(unused)[1:]))
    if _is_evaluated(unused):
        return False
    parts = _parts(unused)
    reads = any(map(_reads_memory, parts))
    is_a_read_after_an_effect = unused["valueCategory"] == "lvalue" and any(map(_is_evaluated, parts))
    is_kept = reads and not stands_in_a_for and not is_a_read_after_an_effect
    return not is_kept and (reads or any(map(_can_fail, parts)))


def _unused_parts(node: dict) -> list[tuple[dict, bool]]:
    if node.get("opcode") == COMMA:
        return [(inner(node)[0], False)]
    if node[KIND_KEY] not in HOLD_STATEMENTS:
        return []
    parts, condition_at = node.get(INNER_KEY) or [], CONDITION_AT.get(node[KIND_KEY])
    if node[KIND_KEY] == IF and all(map(_does_nothing, parts[1:])):
        condition_at = None
    body_at = len(parts) - 1 if node[KIND_KEY] == FOR else 0
    return [(part, at < body_at) for at, part in enumerate(parts) if _is_an_expression(part) and at != condition_at]


def expressions_that_frama_c_drops(unit: Unit) -> Iterator[dict]:
    values: set[int] = set()
    for node in unit.nodes():
        if node[KIND_KEY] == STATEMENT_EXPRESSION:
            values |= {id(part) for part in _last_expression(node)}
        for unused, stands_in_a_for in _unused_parts(node):
            if id(unused) not in values and _loses_an_error(unused, stands_in_a_for):
                yield unused
