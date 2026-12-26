from __future__ import annotations

import re
from collections.abc import Iterator
from itertools import chain

from leanc.rules.address_values import POINTER_TO_INTEGER
from leanc.rules.cbmc_library_models import CBMC_LIBRARY_MODELS
from leanc.rules.clang_nodes import (
    ADDRESS_OF, ARRAY_DECAY, BINARY_OPERATOR, CALL, DEREFERENCE, PARENTHESES, SUBSCRIPT, UNARY_OPERATOR, called_function, evaluated_nodes,
    inner, nodes, type_text,
)
from leanc.rules.clang_tree import CASTS, Wrap, end_offset, source_offset
from leanc.rules.inserted_checks import KNOWN_OBJECT, NOT_NULL
from leanc.rules.library_models import CPROVER_NAME_PREFIX, OWN_MODELS
from leanc.rules.object_lifetimes import COMPOUND_LITERAL
from leanc.rules.pointer_checks import (
    INTEGER_TO_POINTER, VECTOR_LENGTH, comparisons_as_written, is_a_computed_address, points_to_an_object, points_to_data,
)

__all__ = [
    "COMPARED", "KNOWN_OBJECT_CHECK", "KNOWN_OBJECT_FUNCTIONS", "MOVED_POINTER", "NO_KNOWN_PLACE", "PLACE_CHECK", "compared_pointers",
    "known_object_checks", "known_place", "not_null",
]

USED_POINTER, KNOWN_POINTER = "lean_c_pointer_used", "lean_c_pointer_known"
KNOWN_OBJECT_CHECK = "__VERIFIER_known_object"
NOT_NULL_ONLY = f"{KNOWN_OBJECT_CHECK}_not_null"
SAME_POINTER, MOVED_POINTER = f"{KNOWN_OBJECT_CHECK}_same", f"{KNOWN_OBJECT_CHECK}_moved"
PLACE_CHECK, PROBED = f"{KNOWN_OBJECT_CHECK}_place", "lean_c_pointer_probed"
KNOWN_OBJECT_FUNCTIONS = (KNOWN_OBJECT_CHECK, NOT_NULL_ONLY, SAME_POINTER, MOVED_POINTER, PLACE_CHECK)
STATEMENT_EXPRESSION, ATOMIC_BUILT_IN = "StmtExpr", "AtomicExpr"
CONDITIONAL, CONDITIONALS = "ConditionalOperator", frozenset({"ConditionalOperator", "BinaryConditionalOperator"})
BUILT_IN_RE, STREAM_RE = re.compile(r"__builtin_(?!va_)|__sync_"), re.compile(r"\b(?:FILE|_IO_FILE)\b")
NO_KNOWN_PLACE = f'__CPROVER_assert(0, "{KNOWN_OBJECT}"); '
OPENING = f"({{ __auto_type {USED_POINTER} = ("
DECLARED = f"); _Bool {PROBED}, {KNOWN_OBJECT_CHECK}(const void *); const void *{NOT_NULL_ONLY}(const void *), *{SAME_POINTER}(const void *); "


def _probe(check: str, pointer: str) -> str:
    return f'if ({PROBED}) {{ __CPROVER_assert({check}({pointer}), "{KNOWN_OBJECT}"); {NOT_NULL_ONLY}(0); }}'


def _used_as(function: str) -> str:
    known = f"__auto_type {KNOWN_POINTER} = (__typeof__({USED_POINTER})){function}({USED_POINTER})"
    return f"{known}; {_probe(KNOWN_OBJECT_CHECK, KNOWN_POINTER)} {KNOWN_POINTER}; }})"


ACCESSED = f'{DECLARED}__CPROVER_assert({USED_POINTER} != 0, "{NOT_NULL}"); {_used_as(NOT_NULL_ONLY)}'
GIVEN = f"{DECLARED}{_used_as(SAME_POINTER)}"
COMPARED = f"); const void *{MOVED_POINTER}(const void *); (__typeof__({USED_POINTER})){MOVED_POINTER}({USED_POINTER}); }})"


def not_null(pointer: str) -> str:
    return f'__CPROVER_assert({pointer} != 0, "{NOT_NULL}"); __CPROVER_assume({pointer} != 0); '


def known_place(pointer: str) -> str:
    declared = f"_Bool {PROBED}, {PLACE_CHECK}(const void *); const void *{NOT_NULL_ONLY}(const void *);"
    return f"{{ {declared} {_probe(PLACE_CHECK, pointer)} }} "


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
    name = called_function(call) if call["kind"] == CALL else None
    return name is None or name in CBMC_LIBRARY_MODELS | OWN_MODELS or BUILT_IN_RE.match(name) is not None


def _gives_its_arguments_to_the_project(call: dict) -> bool:
    return call["kind"] == CALL and not _reads_through_its_arguments(call) and not called_function(call).startswith(CPROVER_NAME_PREFIX)


def _check(access: dict, operand: dict, pointer: dict) -> str | None:
    if access["kind"] in (CALL, ATOMIC_BUILT_IN):
        is_read = _reads_through_its_arguments(access) and STREAM_RE.search(type_text(operand)) is None
        return GIVEN if is_read and points_to_an_object(operand) else None
    is_moved = access["kind"] == SUBSCRIPT or pointer is not operand
    return ACCESSED if is_moved or points_to_an_object(operand) or is_a_computed_address(_without_casts(operand)) else None


def _holds_a_literal(pointer: dict) -> bool:
    return any(node["kind"] == COMPOUND_LITERAL for node in nodes(pointer))


def _beside_a_literal(operand: dict) -> list[dict]:
    chosen = _without_casts(operand)
    if chosen["kind"] not in CONDITIONALS or not _holds_a_literal(chosen):
        return [operand]
    parts = inner(chosen)
    arms = parts[1:] if chosen["kind"] == CONDITIONAL else [parts[0], parts[-1]]
    return [pointer for arm in arms for pointer in _beside_a_literal(arm)]


def _uses(root: dict) -> Iterator[tuple[dict, str | None]]:
    for access, is_constant in evaluated_nodes(root):
        operands = [] if is_constant or _gives_its_arguments_to_the_project(access) else _pointer_operands(access)
        for operand in chain.from_iterable(map(_beside_a_literal, operands)):
            pointer = _moved_pointer(operand)
            check = _check(access, operand, pointer)
            if check is None or not _names_its_object(pointer):
                yield operand if check is None else pointer, check


def known_object_checks(root: dict, text: str) -> tuple[Wrap, ...] | None:
    uses = list(_uses(root))
    unchecked = (part for pointer, check in uses if check is None for part in nodes(pointer))
    if USED_POINTER in text or KNOWN_OBJECT_CHECK in text or any(map(_may_look_checked, unchecked)):
        return None
    if any(check is not None and _holds_a_literal(pointer) for pointer, check in uses):
        return None
    return tuple(Wrap(source_offset(pointer), end_offset(pointer), OPENING, check) for pointer, check in uses if check)


def _looks_at_its_operand(node: dict) -> bool:
    name = called_function(node) if node["kind"] == CALL else None
    return node.get("castKind") == POINTER_TO_INTEGER or (name or "").startswith(CPROVER_NAME_PREFIX)


def compared_pointers(root: dict) -> tuple[Wrap, ...]:
    looked_at = [node for node, is_constant in evaluated_nodes(root) if not is_constant and _looks_at_its_operand(node)]
    operands = (operand for node in [*comparisons_as_written(root), *looked_at] for operand in inner(node))
    pointers = (operand for operand in operands if points_to_data(operand) and not _names_its_object(operand))
    return tuple(Wrap(source_offset(pointer), end_offset(pointer), OPENING, COMPARED) for pointer in pointers)
