from __future__ import annotations

from collections.abc import Callable, Iterator

from leanc.lang.clang_ast import FUNCTION_BODY_KIND, INNER_KEY, KIND_KEY
from leanc.rules.clang_nodes import (
    ADDRESS_OF, BINARY_OPERATOR, CALL, COMPOUND_ASSIGNMENT, DEREFERENCE, LOAD, PARENTHESES, STEPS, SUBSCRIPT, UNARY_OPERATOR, Unit, inner,
)

__all__ = ["DROPPED_CHECK", "dropped_checks"]

DROPPED_CHECK = (
    "Frama-C leaves out an expression whose value nobody uses, and with it the check for a division by zero, an overflow, an invalid shift "
    "or a read outside an object in it; delete the expression, or store its value in a variable"
)
IF, FOR, STATEMENT_EXPRESSION = "IfStmt", "ForStmt", "StmtExpr"
FOR_PARTS_WITHOUT_A_USE = (0, 3, 4)
DO, ATTRIBUTED, NOTHING = "DoStmt", "AttributedStmt", "NullStmt"
LAST_PART_IS_A_STATEMENT = frozenset({"WhileStmt", "SwitchStmt", "LabelStmt", "CaseStmt", "DefaultStmt", ATTRIBUTED})
LEFT_OUT_WITH_THEIR_PARTS = frozenset({IF, DO, ATTRIBUTED})
ATTRIBUTE_SUFFIX = "Attr"
EXPRESSION_KINDS = ("Expr", "Operator", "Literal")
TO_VOID, FLOAT_TO_INTEGER = "ToVoid", "FloatingToIntegral"
ASSIGNMENT, COMMA, MINUS, EXTENSION = "=", ",", "-", "__extension__"
READS_THE_SAME_PLACE = frozenset({LOAD, "NoOp", TO_VOID})
KINDS_WITH_KEPT_READS = frozenset({"ConditionalOperator", "BinaryConditionalOperator"})
OPERATORS_WITH_KEPT_READS = frozenset({"&&", "||"})
LVALUE = "lvalue"
CHECKED_OPERATORS = frozenset({"+", "-", "*", "/", "%", "<<", ">>"})


def _is_an_expression(node: dict) -> bool:
    return node.get(KIND_KEY, "").endswith(EXPRESSION_KINDS)


def _changes_something(node: dict) -> bool:
    kind = node[KIND_KEY]
    return kind in (CALL, COMPOUND_ASSIGNMENT) or node.get("opcode") in STEPS or (kind == BINARY_OPERATOR and node["opcode"] == ASSIGNMENT)


def _reads_memory(node: dict) -> bool:
    is_a_dereference = node[KIND_KEY] == UNARY_OPERATOR and node["opcode"] == DEREFERENCE
    return node[KIND_KEY] == SUBSCRIPT or is_a_dereference or bool(node.get("isArrow"))


def _is_an_element(node: dict) -> bool:
    return node[KIND_KEY] == SUBSCRIPT


def _some_part(expression: dict, has_the_property: Callable[[dict], bool]) -> bool:
    return has_the_property(expression) or any(_some_part(part, has_the_property) for part in inner(expression))


def _value_of_the_block(statement_expression: dict) -> list[dict]:
    return [part for part in inner(inner(statement_expression)[0])[-1:] if _is_an_expression(part)]


def _holds_a_check(expression: dict) -> bool:
    kind = expression[KIND_KEY]
    if _changes_something(expression):
        return False
    if kind == STATEMENT_EXPRESSION:
        return any(map(_holds_a_check, _value_of_the_block(expression)))
    return (
        (kind == BINARY_OPERATOR and expression["opcode"] in CHECKED_OPERATORS)
        or (kind == UNARY_OPERATOR and expression["opcode"] == MINUS)
        or (kind == UNARY_OPERATOR and expression["opcode"] == ADDRESS_OF and _some_part(expression, _is_an_element))
        or expression.get("castKind") == FLOAT_TO_INTEGER
        or any(map(_holds_a_check, inner(expression)))
    )


def _loses_a_read(value: dict, stands_in_a_for: bool, after_a_change: bool = False) -> bool:
    kind, opcode, parts = value[KIND_KEY], value.get("opcode"), inner(value)
    if kind == BINARY_OPERATOR and opcode == COMMA:
        return _loses_a_read(parts[1], stands_in_a_for, after_a_change or _some_part(parts[0], _changes_something))
    if kind == PARENTHESES or value.get("castKind") in READS_THE_SAME_PLACE or opcode == EXTENSION:
        return _loses_a_read(parts[0], stands_in_a_for, after_a_change)
    if kind == STATEMENT_EXPRESSION:
        return any(_loses_a_read(part, stands_in_a_for, after_a_change) for part in _value_of_the_block(value))
    if _changes_something(value) or kind in KINDS_WITH_KEPT_READS or opcode in OPERATORS_WITH_KEPT_READS or not _some_part(value, _reads_memory):
        return False
    return stands_in_a_for or (value["valueCategory"] == LVALUE and (after_a_change or _some_part(value, _changes_something)))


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
        for part in filter(_is_an_expression, _parts_without_a_use(node, id(node) in values)):
            is_a_condition = node[KIND_KEY] == IF and part is inner(node)[0]
            stands_in_a_for = node[KIND_KEY] == FOR and part is not node[INNER_KEY][-1]
            if _holds_a_check(part) or (not is_a_condition and _loses_a_read(part, stands_in_a_for)):
                yield part
