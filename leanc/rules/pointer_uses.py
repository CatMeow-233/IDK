from __future__ import annotations

from collections.abc import Iterable, Iterator
from dataclasses import replace

from leanc.rules.clang_nodes import (
    ADDRESS_OF, ARRAY_DECAY, BINARY_OPERATOR, CALL, DEREFERENCE, PARENTHESES, SUBSCRIPT, UNARY_OPERATOR, evaluated_nodes, inner, nodes,
    type_text,
)
from leanc.rules.clang_tree import CASTS, Wrap, end_offset, source_offset
from leanc.rules.inserted_checks import KNOWN_OBJECT, NOT_NULL
from leanc.rules.pointer_checks import code_of_assumptions, points_to_an_object

__all__ = ["KNOWN_OBJECT_CHECK", "not_null", "not_null_checks", "with_known_objects"]

USED_POINTER = "lean_c_pointer_used"
KNOWN_OBJECT_CHECK = "__VERIFIER_leanc_known_object"
STATEMENT_EXPRESSION = "StmtExpr"
OPENING = f"({{ __auto_type {USED_POINTER} = ("
VALUE = f"{USED_POINTER}; }})"


def not_null(pointer: str) -> str:
    return f'__CPROVER_assert({pointer} != 0, "{NOT_NULL}"); __CPROVER_assume({pointer} != 0); '


def _pointer_operands(access: dict) -> list[dict]:
    is_an_access = access["kind"] == SUBSCRIPT or access.get("isArrow") or (access["kind"] == UNARY_OPERATOR and access["opcode"] == DEREFERENCE)
    return [operand for operand in inner(access) if "*" in type_text(operand)] if is_an_access else []


def _without_casts(pointer: dict) -> dict:
    while pointer["kind"] in (PARENTHESES, *CASTS) and "*" in type_text(inner(pointer)[0]) and pointer.get("castKind") != ARRAY_DECAY:
        [pointer] = inner(pointer)
    return pointer


def _moved_pointer(pointer: dict) -> dict:
    while (moved := _without_casts(pointer))["kind"] == BINARY_OPERATOR and moved["opcode"] in ("+", "-"):
        [pointer] = [operand for operand in inner(moved) if "*" in type_text(operand)]
    return pointer


def _names_its_object(pointer: dict) -> bool:
    plain = _without_casts(pointer)
    return plain.get("castKind") == ARRAY_DECAY or (plain["kind"] == UNARY_OPERATOR and plain["opcode"] == ADDRESS_OF)


def _is_a_pointer_from_statements(node: dict) -> bool:
    return node["kind"] == STATEMENT_EXPRESSION and "*" in type_text(node)


def _uses(root: dict) -> Iterator[tuple[dict, bool]]:
    assumed = code_of_assumptions(root)
    for access, is_constant in evaluated_nodes(root):
        if access["kind"] == CALL:
            yield from ((argument, False) for argument in inner(access)[1:])
        for pointer in [] if is_constant else map(_moved_pointer, _pointer_operands(access)):
            takes_a_check = id(access) not in assumed and points_to_an_object(pointer)
            if not (takes_a_check and _names_its_object(pointer)):
                yield pointer, takes_a_check


def not_null_checks(root: dict, text: str) -> tuple[Wrap, ...] | None:
    uses = list(_uses(root))
    unchecked = (part for pointer, takes_a_check in uses if not takes_a_check for part in nodes(pointer))
    if USED_POINTER in text or KNOWN_OBJECT_CHECK in text or any(map(_is_a_pointer_from_statements, unchecked)):
        return None
    closing = f"); {not_null(USED_POINTER)}{VALUE}"
    return tuple(Wrap(source_offset(pointer), end_offset(pointer), OPENING, closing) for pointer, takes_a_check in uses if takes_a_check)


def with_known_objects(checks: Iterable[Wrap]) -> tuple[Wrap, ...]:
    known = f'_Bool {KNOWN_OBJECT_CHECK}(const void *); __CPROVER_assert({KNOWN_OBJECT_CHECK}({USED_POINTER}), "{KNOWN_OBJECT}"); {VALUE}'
    return tuple(replace(check, closing=check.closing.replace(VALUE, known)) for check in checks)
