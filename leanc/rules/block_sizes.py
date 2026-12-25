from __future__ import annotations

from collections.abc import Iterable
from itertools import chain

from leanc.rules import clang_tree
from leanc.rules.address_values import POINTER_TO_INTEGER, is_a_member_offset
from leanc.rules.array_sizes import VARIABLE_SIZE_RE
from leanc.rules.clang_nodes import (
    BINARY_OPERATOR, CALL, CASTS, LOAD, MEMBER, PARENTHESES, REFERENCE, SUBSCRIPT, UNARY_OPERATOR, UNEVALUATED, Unit, called_function, inner,
    nodes,
)
from leanc.rules.clang_tree import INTEGERS, as_written, spelled_type

__all__ = ["may_misread_a_block_size"]

ALLOCATORS = frozenset({"malloc", "calloc", "realloc"})
SIZEOF, OFFSET = "sizeof", "OffsetOfExpr"
OBJECT_SIZES = frozenset({"__CPROVER_OBJECT_SIZE", "__CPROVER_POINTER_OFFSET", "__builtin_object_size"})
PRODUCT, SUMS, QUOTIENTS = "*", frozenset({"+", "-"}), frozenset({"/", "%"})
ARITHMETIC = {BINARY_OPERATOR: SUMS | QUOTIENTS | {PRODUCT, "<<", ">>", "&", "|", "^"}, UNARY_OPERATOR: SUMS | {"~"}}
COMPARISONS = frozenset({"==", "!=", "<", ">", "<=", ">="})
DROPPED, TO_UNION = "ToVoid", "ToUnion"
CONDITIONAL = "ConditionalOperator"
LITERAL = "IntegerLiteral"
SIZE_BITS = 64
PARTS_OF_A_PLACE = frozenset({REFERENCE, MEMBER, SUBSCRIPT, LITERAL, PARENTHESES, UNARY_OPERATOR, BINARY_OPERATOR, *CASTS})


def _is_sizeof(node: dict) -> bool:
    return node["kind"] == UNEVALUATED and node.get("name") == SIZEOF


def _is_a_distance(node: dict) -> bool:
    if node["kind"] == OFFSET:
        return bool(inner(node))
    return node.get("castKind") == POINTER_TO_INTEGER and not is_a_member_offset(node)


def _is_a_measure(node: dict) -> bool:
    return _is_sizeof(node) or _is_a_distance(node) or (node["kind"] == CALL and called_function(node) in OBJECT_SIZES)


def _holds_a_measure(node: dict) -> bool:
    return any(map(_is_a_measure, nodes(node)))


def _names_an_array_of_variable_size(root: dict) -> bool:
    return any(VARIABLE_SIZE_RE.search(spelled_type(node.get(key))) for node in clang_tree.nodes(root) for key in ("type", "argType"))


def _is_arithmetic(node: dict) -> bool:
    return node["kind"] in (PARENTHESES, *CASTS) or node.get("opcode") in ARITHMETIC.get(node["kind"], ())


def _is_constant(node: dict) -> bool:
    return all(part["kind"] == LITERAL or _is_sizeof(part) or _is_arithmetic(part) for part in nodes(node))


def _is_the_place_of_an_object(node: dict) -> bool:
    return all(part["kind"] in PARTS_OF_A_PLACE and part.get("castKind") != TO_UNION for part in nodes(node))


def _is_a_count(node: dict) -> bool:
    kind = INTEGERS.get(spelled_type(node.get("type")))
    if kind is None or kind.bits < SIZE_BITS:
        return kind is not None
    if node.get("castKind") == LOAD:
        return _is_the_place_of_an_object(node)
    if node["kind"] == CONDITIONAL:
        return all(map(_is_a_count, inner(node)[1:]))
    if node["kind"] in (PARENTHESES, *CASTS) or (node["kind"] == BINARY_OPERATOR and node["opcode"] in SUMS):
        return all(map(_is_a_count, inner(node)))
    return node["kind"] == LITERAL


def _is_read_right(size: dict) -> bool:
    if not _holds_a_measure(size) or _is_constant(size):
        return True
    size = as_written(size)
    if size["kind"] != BINARY_OPERATOR:
        return False
    if size["opcode"] in SUMS:
        return all(map(_is_read_right, inner(size)))
    counts = [operand for operand in inner(size) if not _is_sizeof(as_written(operand))]
    return size["opcode"] == PRODUCT and len(counts) == 1 and not _holds_a_measure(counts[0]) and _is_a_count(counts[0])


def _parts_that_end(node: dict, ends: bool, allocators: frozenset[str]) -> list[tuple[dict, bool]]:
    parts = inner(node)
    if node["kind"] == CALL and called_function(node) in allocators:
        return [(part, _is_read_right(part)) for part in parts]
    if node.get("castKind") == DROPPED or (node.get("opcode") in COMPARISONS and all(map(_is_constant, parts))):
        return [(part, True) for part in parts]
    if node.get("opcode") in QUOTIENTS:
        return list(zip(parts, (ends, True), strict=True))
    return [(part, ends and _is_arithmetic(node)) for part in parts]


def _a_measure_goes_on(root: dict, allocators: frozenset[str]) -> bool:
    pending = [(root, False)]
    while pending:
        node, ends = pending.pop()
        if _is_a_measure(node) and not ends:
            return True
        pending += _parts_that_end(node, ends, allocators)
    return False


def may_misread_a_block_size(units: Iterable[Unit]) -> bool:
    listed = list(units)
    allocators = ALLOCATORS - frozenset(chain.from_iterable(unit.functions for unit in listed))
    declarations = chain.from_iterable(unit.declarations for unit in listed)
    return any(_a_measure_goes_on(root, allocators) or _names_an_array_of_variable_size(root) for root in declarations)
