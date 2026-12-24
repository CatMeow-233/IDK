from __future__ import annotations

from collections.abc import Callable, Iterator
from enum import Enum, auto

from leanc.lang.clang_ast import FUNCTION_BODY_KIND, INNER_KEY, KIND_KEY
from leanc.rules.clang_nodes import (
    ADDRESS_OF, BINARY_OPERATOR, CASTS, COMPOUND_ASSIGNMENT, DEREFERENCE, LOAD, STEPS, SUBSCRIPT, UNARY_OPERATOR, Unit, inner,
)
from leanc.rules.frama_c_values import (
    STATEMENT_EXPRESSION, calls_a_function, chooses_a_part, is_a_sequence, is_an_expression, may_be_constant, parts_taken_as_the_value,
    value_of_the_block,
)
from leanc.rules.gap_kinds import GapKind

__all__ = ["DROPPED_CHECK", "dropped_checks"]

DROPPED_CHECK = GapKind(
    "Frama-C leaves out an expression whose value nobody uses, and with it the check for a division by zero, an overflow, an invalid shift "
    "or a read outside an object in it; delete the expression, or store its value in a variable",
    rule_id="dropped-check",
)
IF, FOR, DO, ATTRIBUTED = "IfStmt", "ForStmt", "DoStmt", "AttributedStmt"
FOR_PARTS_WITHOUT_A_USE = (0, 3, 4)
LAST_PART_IS_A_STATEMENT = frozenset({"WhileStmt", "SwitchStmt", "LabelStmt", "CaseStmt", "DefaultStmt", ATTRIBUTED})
KEPT_STATEMENTS = (LAST_PART_IS_A_STATEMENT - {ATTRIBUTED}) | {
    FUNCTION_BODY_KIND, FOR, "ReturnStmt", "GotoStmt", "IndirectGotoStmt", "BreakStmt", "ContinueStmt", "GCCAsmStmt",
}
TO_VOID, FLOAT_TO_INTEGER = "ToVoid", "FloatingToIntegral"
ASSIGNMENT, MINUS = "=", "-"
READS_THE_SAME_PLACE = frozenset({LOAD, "NoOp", TO_VOID})
LVALUE = "lvalue"
CHECKED_OPERATORS = frozenset({"+", "-", "*", "/", "%", "<<", ">>"})


class _Place(Enum):
    STEP_OF_A_FOR = auto()
    STATEMENT = auto()
    BEHIND_A_STATEMENT = auto()
    WHERE_READS_ARE_KEPT = auto()


def _changes_something(node: dict) -> bool:
    is_an_assignment = node[KIND_KEY] == COMPOUND_ASSIGNMENT or (node[KIND_KEY] == BINARY_OPERATOR and node["opcode"] == ASSIGNMENT)
    return is_an_assignment or calls_a_function(node) or node.get("opcode") in STEPS


def _takes_a_statement(node: dict) -> bool:
    return _changes_something(node) or chooses_a_part(node) or is_a_sequence(node) or node[KIND_KEY] == STATEMENT_EXPRESSION


def _reads_memory(node: dict) -> bool:
    is_a_dereference = node[KIND_KEY] == UNARY_OPERATOR and node["opcode"] == DEREFERENCE
    return node[KIND_KEY] == SUBSCRIPT or is_a_dereference or bool(node.get("isArrow"))


def _is_an_element(node: dict) -> bool:
    return node[KIND_KEY] == SUBSCRIPT


def _some_part(expression: dict, has_the_property: Callable[[dict], bool]) -> bool:
    return has_the_property(expression) or any(_some_part(part, has_the_property) for part in inner(expression))


def _parts_that_may_be_dropped(expression: dict) -> list[dict]:
    parts = inner(expression)
    if expression[KIND_KEY] == STATEMENT_EXPRESSION:
        return value_of_the_block(expression)
    if not chooses_a_part(expression) or may_be_constant(parts[0]):
        return parts
    if expression[KIND_KEY] == BINARY_OPERATOR:
        return []
    return parts if all(map(_may_be_left_out, parts[1:])) else parts[1:]


def _holds_a_check(expression: dict) -> bool:
    kind = expression[KIND_KEY]
    if _changes_something(expression):
        return False
    return (
        (kind == BINARY_OPERATOR and expression["opcode"] in CHECKED_OPERATORS)
        or (kind == UNARY_OPERATOR and expression["opcode"] == MINUS)
        or (kind == UNARY_OPERATOR and expression["opcode"] == ADDRESS_OF and _some_part(expression, _is_an_element))
        or expression.get("castKind") == FLOAT_TO_INTEGER
        or any(map(_holds_a_check, _parts_that_may_be_dropped(expression)))
    )


def _loses_a_read(value: dict, place: _Place) -> bool:
    kind, parts = value[KIND_KEY], inner(value)
    if kind == STATEMENT_EXPRESSION:
        return any(_loses_a_read(part, _Place.STATEMENT) for part in value_of_the_block(value))
    if _changes_something(value):
        return False
    if place is _Place.STATEMENT and _some_part(value, _takes_a_statement):
        place = _Place.BEHIND_A_STATEMENT
    same = parts if value.get("castKind") in READS_THE_SAME_PLACE else parts_taken_as_the_value(value)
    if same or chooses_a_part(value):
        return any(_loses_a_read(part, place if same else _Place.WHERE_READS_ARE_KEPT) for part in same or parts)
    if kind in CASTS and _loses_a_read(parts[0], _Place.WHERE_READS_ARE_KEPT):
        return True
    if place is _Place.WHERE_READS_ARE_KEPT or not _some_part(value, _reads_memory):
        return False
    return place is _Place.STEP_OF_A_FOR or (place is _Place.BEHIND_A_STATEMENT and value["valueCategory"] == LVALUE)


def _may_be_left_out(statement: dict) -> bool:
    kind, parts = statement[KIND_KEY], inner(statement)
    if kind in KEPT_STATEMENTS or _changes_something(statement):
        return False
    if (kind == IF or chooses_a_part(statement)) and may_be_constant(parts[0]):
        return True
    return all(map(_may_be_left_out, inner(*parts) if kind == STATEMENT_EXPRESSION else parts))


def _parts_without_a_use(node: dict, gives_a_value: bool) -> list[dict]:
    kind, parts = node[KIND_KEY], inner(node)
    if kind == FUNCTION_BODY_KIND:
        return parts[:-1] if gives_a_value else parts
    if kind == IF:
        condition, *branches = parts
        return parts if all(map(_may_be_left_out, branches)) else branches
    if kind == FOR:
        return [node[INNER_KEY][index] for index in FOR_PARTS_WITHOUT_A_USE]
    if kind == DO or node.get("castKind") == TO_VOID or is_a_sequence(node):
        return parts[:1]
    return parts[-1:] if kind in LAST_PART_IS_A_STATEMENT else []


def _place_of(part: dict, node: dict) -> _Place:
    if node[KIND_KEY] == IF and part is inner(node)[0]:
        return _Place.WHERE_READS_ARE_KEPT
    return _Place.STEP_OF_A_FOR if node[KIND_KEY] == FOR and part is not node[INNER_KEY][-1] else _Place.STATEMENT


def dropped_checks(unit: Unit) -> Iterator[dict]:
    values: set[int] = set()
    for node in unit.nodes():
        if node[KIND_KEY] == STATEMENT_EXPRESSION:
            values |= {id(part) for part in inner(node)}
        for part in filter(is_an_expression, _parts_without_a_use(node, id(node) in values)):
            if _holds_a_check(part) or _loses_a_read(part, _place_of(part, node)):
                yield part
