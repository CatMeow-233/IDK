from __future__ import annotations

from collections.abc import Iterable, Iterator
from dataclasses import replace

from leanc.rules.clang_nodes import (
    ADDRESS_OF, ARRAY_DECAY, BINARY_OPERATOR, CALL, DEREFERENCE, PARENTHESES, SUBSCRIPT, UNARY_OPERATOR, evaluated_nodes, inner, nodes,
    type_text,
)
from leanc.rules.clang_tree import CASTS, Wrap, end_offset, source_offset
from leanc.rules.inserted_checks import KNOWN_OBJECT, NOT_NULL
from leanc.rules.pointer_checks import INTEGER_TO_POINTER, points_to_an_object

__all__ = ["KNOWN_OBJECT_CHECK", "not_null", "not_null_checks", "with_known_objects"]

USED_POINTER = "lean_c_pointer_used"
KNOWN_OBJECT_CHECK = "__VERIFIER_known_object"
STATEMENT_EXPRESSION = "StmtExpr"
VECTOR_LENGTH = " * sizeof("
OPENING = f"({{ __auto_type {USED_POINTER} = ("
VALUE = f"{USED_POINTER}; }})"


def not_null(pointer: str) -> str:
    return f'__CPROVER_assert({pointer} != 0, "{NOT_NULL}"); __CPROVER_assume({pointer} != 0); '


def _is_a_pointer(node: dict) -> bool:
    return "*" in type_text(node).replace(VECTOR_LENGTH, "")


def _pointer_operands(access: dict) -> list[dict]:
    dereferences = access.get("isArrow") or (access["kind"] == UNARY_OPERATOR and access["opcode"] == DEREFERENCE)
    return list(filter(_is_a_pointer, inner(access))) if dereferences or access["kind"] in (SUBSCRIPT, CALL) else []


def _without_casts(pointer: dict) -> dict:
    while pointer["kind"] in (PARENTHESES, *CASTS) and _is_a_pointer(inner(pointer)[0]) and pointer.get("castKind") != ARRAY_DECAY:
        [pointer] = inner(pointer)
    return pointer


def _moved_pointer(pointer: dict) -> dict:
    while (moved := _without_casts(pointer))["kind"] == BINARY_OPERATOR and moved["opcode"] in ("+", "-"):
        [pointer] = filter(_is_a_pointer, inner(moved))
    return pointer


def _names_its_object(pointer: dict) -> bool:
    plain = _without_casts(pointer)
    return plain.get("castKind") == ARRAY_DECAY or (plain["kind"] == UNARY_OPERATOR and plain["opcode"] == ADDRESS_OF)


def _may_look_checked(node: dict) -> bool:
    return node.get("castKind") == INTEGER_TO_POINTER or (node["kind"] == STATEMENT_EXPRESSION and _is_a_pointer(node))


def _uses(root: dict) -> Iterator[tuple[dict, bool]]:
    for access, is_constant in evaluated_nodes(root):
        for operand in [] if is_constant else _pointer_operands(access):
            pointer = _moved_pointer(operand)
            is_moved = access["kind"] == SUBSCRIPT or pointer is not operand
            if access["kind"] == CALL or not (is_moved or points_to_an_object(operand)):
                yield operand, False
            elif not _names_its_object(pointer):
                yield pointer, True


def not_null_checks(root: dict, text: str) -> tuple[Wrap, ...] | None:
    uses = list(_uses(root))
    unchecked = (part for pointer, takes_a_check in uses if not takes_a_check for part in nodes(pointer))
    if USED_POINTER in text or KNOWN_OBJECT_CHECK in text or any(map(_may_look_checked, unchecked)):
        return None
    closing = f"); {not_null(USED_POINTER)}{VALUE}"
    return tuple(Wrap(source_offset(pointer), end_offset(pointer), OPENING, closing) for pointer, takes_a_check in uses if takes_a_check)


def with_known_objects(checks: Iterable[Wrap]) -> tuple[Wrap, ...]:
    known = f'_Bool {KNOWN_OBJECT_CHECK}(const void *); __CPROVER_assert({KNOWN_OBJECT_CHECK}({USED_POINTER}), "{KNOWN_OBJECT}"); {VALUE}'
    return tuple(replace(check, closing=check.closing.replace(VALUE, known)) for check in checks)
