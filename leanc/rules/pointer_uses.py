from __future__ import annotations

import re
from collections.abc import Iterator

from leanc.rules.cbmc_library_models import CBMC_LIBRARY_MODELS
from leanc.rules.clang_nodes import (
    ADDRESS_OF, ARRAY_DECAY, BINARY_OPERATOR, CALL, DEREFERENCE, PARENTHESES, SUBSCRIPT, UNARY_OPERATOR, called_function, evaluated_nodes,
    inner, nodes, type_text,
)
from leanc.rules.clang_tree import CASTS, Wrap, end_offset, source_offset
from leanc.rules.inserted_checks import KNOWN_OBJECT, NOT_NULL
from leanc.rules.library_models import OWN_MODELS
from leanc.rules.pointer_checks import INTEGER_TO_POINTER, points_to_an_object

__all__ = ["KNOWN_OBJECT_CHECK", "KNOWN_OBJECT_FUNCTIONS", "known_object_checks", "not_null"]

USED_POINTER, KNOWN_POINTER, PROBED = "lean_c_pointer_used", "lean_c_pointer_known", "lean_c_pointer_probed"
KNOWN_OBJECT_CHECK = "__VERIFIER_known_object"
NOT_NULL_ONLY = f"{KNOWN_OBJECT_CHECK}_not_null"
KNOWN_OBJECT_FUNCTIONS = (KNOWN_OBJECT_CHECK, NOT_NULL_ONLY)
STATEMENT_EXPRESSION, ATOMIC_BUILT_IN = "StmtExpr", "AtomicExpr"
BUILT_IN_RE, STREAM_RE = re.compile(r"__builtin_(?!va_)|__sync_"), re.compile(r"\b(?:FILE|_IO_FILE)\b")
VECTOR_LENGTH = " * sizeof("
OPENING = f"({{ __auto_type {USED_POINTER} = ("
DECLARED = f"); _Bool {KNOWN_OBJECT_CHECK}(const void *); const void *{NOT_NULL_ONLY}(const void *); int {PROBED}; "


def _probe(pointer: str) -> str:
    known = f'__CPROVER_assert({KNOWN_OBJECT_CHECK}({pointer}), "{KNOWN_OBJECT}")'
    return f"if ({PROBED} && {pointer}) {{ {known}; {NOT_NULL_ONLY}(0); }} {pointer}; }})"


ACCESSED = (
    f'{DECLARED}__CPROVER_assert({USED_POINTER} != 0, "{NOT_NULL}"); '
    f"__auto_type {KNOWN_POINTER} = (__typeof__({USED_POINTER})){NOT_NULL_ONLY}({USED_POINTER}); {_probe(KNOWN_POINTER)}"
)
GIVEN = f"{DECLARED}{_probe(USED_POINTER)}"


def not_null(pointer: str) -> str:
    return f'__CPROVER_assert({pointer} != 0, "{NOT_NULL}"); __CPROVER_assume({pointer} != 0); '


def _is_a_pointer(node: dict) -> bool:
    return "*" in type_text(node).replace(VECTOR_LENGTH, "")


def _pointer_operands(access: dict) -> list[dict]:
    dereferences = access.get("isArrow") or (access["kind"] == UNARY_OPERATOR and access["opcode"] == DEREFERENCE)
    return list(filter(_is_a_pointer, inner(access))) if dereferences or access["kind"] in (SUBSCRIPT, CALL, ATOMIC_BUILT_IN) else []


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


def _reads_through_its_arguments(call: dict) -> bool:
    if call["kind"] == ATOMIC_BUILT_IN:
        return True
    name = called_function(call) or ""
    return name in CBMC_LIBRARY_MODELS | OWN_MODELS or BUILT_IN_RE.match(name) is not None


def _check(access: dict, operand: dict, pointer: dict) -> str | None:
    if access["kind"] in (CALL, ATOMIC_BUILT_IN):
        is_read = _reads_through_its_arguments(access) and STREAM_RE.search(type_text(operand)) is None
        return GIVEN if is_read and points_to_an_object(operand) else None
    is_moved = access["kind"] == SUBSCRIPT or pointer is not operand
    return ACCESSED if is_moved or points_to_an_object(operand) else None


def _uses(root: dict) -> Iterator[tuple[dict, str | None]]:
    for access, is_constant in evaluated_nodes(root):
        for operand in [] if is_constant else _pointer_operands(access):
            pointer = _moved_pointer(operand)
            check = _check(access, operand, pointer)
            if check is None or not _names_its_object(pointer):
                yield operand if check is None else pointer, check


def known_object_checks(root: dict, text: str) -> tuple[Wrap, ...] | None:
    uses = list(_uses(root))
    unchecked = (part for pointer, check in uses if check is None for part in nodes(pointer))
    if USED_POINTER in text or KNOWN_OBJECT_CHECK in text or any(map(_may_look_checked, unchecked)):
        return None
    return tuple(Wrap(source_offset(pointer), end_offset(pointer), OPENING, check) for pointer, check in uses if check)
