from __future__ import annotations

import re
from collections.abc import Iterable
from itertools import chain

from leanc.rules.clang_nodes import (
    BINARY_OPERATOR, CALL, CASTS, DEREFERENCE, MEMBER, PARENTHESES, REFERENCE, SUBSCRIPT, UNARY_OPERATOR, UNEVALUATED, Unit, called_function,
    inner, nodes,
)
from leanc.rules.clang_tree import INTEGERS, as_written, children, spelled_type

__all__ = ["may_misread_a_block_size"]

ALLOCATORS = frozenset({"malloc", "calloc", "realloc"})
TAKE_A_SIZE = frozenset({
    "memcpy", "memmove", "memset", "__builtin_memset", "bzero", "memcmp", "strncpy", "strncat", "strncmp", "strncasecmp", "printf", "fprintf",
})
SIZEOF, OBJECT_SIZES = "sizeof", frozenset({"__CPROVER_OBJECT_SIZE", "__builtin_object_size"})
PRODUCT, SUMS, QUOTIENTS = "*", frozenset({"+", "-"}), frozenset({"/", "%"})
ARITHMETIC = {BINARY_OPERATOR: SUMS | QUOTIENTS | {PRODUCT, "<<", ">>", "&", "|", "^"}, UNARY_OPERATOR: SUMS | {"~"}}
COMPARISONS = frozenset({"==", "!=", "<", ">", "<=", ">="})
DROPPED = "ToVoid"
CONDITIONAL = "ConditionalOperator"
LITERAL = "IntegerLiteral"
SIZE_BITS = 64
VALUES_OF_OBJECTS = frozenset({REFERENCE, MEMBER, SUBSCRIPT})
_VARIABLE_LENGTH_RE = re.compile(r"\[\d*[^\d\]]")


def _is_sizeof(node: dict) -> bool:
    return node["kind"] == UNEVALUATED and node.get("name") == SIZEOF


def _is_a_measure(node: dict) -> bool:
    return _is_sizeof(node) or (node["kind"] == CALL and called_function(node) in OBJECT_SIZES)


def _holds_a_measure(node: dict) -> bool:
    return any(map(_is_a_measure, nodes(node)))


def _has_a_variable_length(size: dict) -> bool:
    measured = size.get("argType") or children(size)[0].get("type")
    return _VARIABLE_LENGTH_RE.search(spelled_type(measured)) is not None


def _is_arithmetic(node: dict) -> bool:
    return node["kind"] in (PARENTHESES, *CASTS) or node.get("opcode") in ARITHMETIC.get(node["kind"], ())


def _is_constant(node: dict) -> bool:
    return all(part["kind"] == LITERAL or _is_sizeof(part) or _is_arithmetic(part) for part in nodes(node))


def _is_a_count(node: dict) -> bool:
    kind = INTEGERS.get(spelled_type(node.get("type")))
    if kind is None or kind.bits < SIZE_BITS:
        return kind is not None
    if node["kind"] == CONDITIONAL:
        return all(map(_is_a_count, inner(node)[1:]))
    if node["kind"] in (PARENTHESES, *CASTS) or (node["kind"] == BINARY_OPERATOR and node["opcode"] in SUMS):
        return all(map(_is_a_count, inner(node)))
    return node["kind"] in VALUES_OF_OBJECTS | {LITERAL} or (node["kind"], node.get("opcode")) == (UNARY_OPERATOR, DEREFERENCE)


def _is_read_right(size: dict) -> bool:
    if not _holds_a_measure(size) or _is_constant(size):
        return True
    size = as_written(size)
    if size["kind"] != BINARY_OPERATOR:
        return False
    operands = [as_written(operand) for operand in inner(size)]
    if size["opcode"] in SUMS:
        return all(map(_is_read_right, operands))
    counts = [operand for operand in operands if not _is_sizeof(operand)]
    return size["opcode"] == PRODUCT and len(counts) == 1 and not _holds_a_measure(counts[0]) and _is_a_count(counts[0])


def _parts_that_end(node: dict, ends: bool, library: frozenset[str]) -> list[tuple[dict, bool]]:
    parts = inner(node)
    if node["kind"] == CALL:
        called = called_function(node)
        is_allocator = called in ALLOCATORS & library
        return [(parts[0], False), *((part, _is_read_right(part) if is_allocator else called in library) for part in parts[1:])]
    if node.get("opcode") in COMPARISONS or node.get("castKind") == DROPPED:
        return [(part, True) for part in parts]
    if node.get("opcode") in QUOTIENTS:
        return list(zip(parts, (ends, True), strict=True))
    return [(part, ends and _is_arithmetic(node)) for part in parts]


def _a_measure_goes_on(root: dict, library: frozenset[str]) -> bool:
    pending = [(root, False)]
    while pending:
        node, ends = pending.pop()
        if _is_a_measure(node) and not ends or _is_sizeof(node) and _has_a_variable_length(node):
            return True
        pending += _parts_that_end(node, ends, library)
    return False


def may_misread_a_block_size(units: Iterable[Unit]) -> bool:
    listed = list(units)
    library = (ALLOCATORS | TAKE_A_SIZE) - frozenset(chain.from_iterable(unit.functions for unit in listed))
    return any(_a_measure_goes_on(declaration, library) for unit in listed for declaration in unit.declarations)
