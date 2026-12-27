from __future__ import annotations

import re
import sys
from collections.abc import Collection, Iterable, Iterator
from dataclasses import dataclass
from enum import Enum
from math import prod
from typing import Any

from leanc.backends.cbmc.function_references import function_references, operands, without_casts
from leanc.backends.cbmc.symbol_records import BIT_FIELD_TYPE, COMPLEX_TYPE, RECORD_TAG_TYPES, SEQUENCE_TYPES, TypeSizes, UnreadableType
from leanc.backends.cbmc.symbol_table import (
    CODE_TYPE_ID, CPROVER_PREFIX, IDENTIFIER_KEY, SOURCE_LOCATION_KEY, SYMBOL_EXPRESSION_ID, SymbolTable, named_sub, node_id,
)
from leanc.rules.inserted_checks import INSERTED_PREFIX
from leanc.rules.library_models import MOVING_ALLOCATOR, OWN_ALLOCATORS
from leanc.rules.named_arrays import ELEMENT_FITS
from leanc.rules.record_layout import BITS_PER_BYTE

__all__ = ["ALLOCATORS", "CBMC_LONGEST_FLATTENED_ARRAY", "BlocksOfAnySize", "ObjectSizes", "blocks_of_any_size", "object_sizes"]

CBMC_LONGEST_FLATTENED_ARRAY = 1000
HEAP_ALLOCATORS = OWN_ALLOCATORS | {MOVING_ALLOCATOR}
STACK_ALLOCATORS = frozenset({"alloca", "__builtin_alloca"})
ALLOCATORS = HEAP_ALLOCATORS | STACK_ALLOCATORS
WRITERS = frozenset({"memcpy", "memmove", "memset", "__builtin_memset", "bzero", "memcmp"})
FIRST_SIZE_ARGUMENT = {MOVING_ALLOCATOR: 1}
SIZEOF_TYPE_KEY = "#c_sizeof_type"
CONSTANT_ID = "constant"
ADDRESS_ID = "address_of"
SIDE_EFFECT_ID, STATEMENT_EXPRESSION = "side_effect", "statement_expression"
OF_LEAN_C = (INSERTED_PREFIX, "__VERIFIER_", "__CPROVER_assert")
SIZES_OF_LEAN_C = frozenset({ELEMENT_FITS})
COMPOUND_LITERAL_ID = "compound_literal"
ALLOCATE_STATEMENT = "allocate"
STRUCT_TAG = "struct_tag"
EQUAL_PARTS = SEQUENCE_TYPES | {COMPLEX_TYPE}
BOOL_TYPE, POINTER_TYPE = "c_bool", "pointer"
MORE_THAN_A_BYTE = 2
LONGEST_NUMBER = 8
TYPES_WITHOUT_AN_OBJECT = frozenset({CODE_TYPE_ID, "bool", "empty", "struct"})
ARITHMETIC = {"*": prod, "+": sum}
HEXADECIMAL_BASE = 16
HEXADECIMAL_RE = re.compile(r"[0-9A-Fa-f]+")
UNKNOWN_SIZE = sys.maxsize
FLEXIBLE_KEY = "#flexible_array_member"
ALWAYS = "1"
ANY_STORE = (ALWAYS, ALWAYS)


@dataclass(frozen=True)
class ObjectSizes:
    longest_element: int
    longest_block_element: int
    window: int
    every_object_fits: bool
    every_named_object_fits: bool
    other_objects: bool
    cut_records: frozenset[tuple[str, str]] = frozenset({ANY_STORE})
    without_elements: frozenset[int] = frozenset()
    lossy_places: frozenset[tuple[int, str]] = frozenset()
    long_elements_stay: bool = False


class BlocksOfAnySize(Enum):
    NONE = 0
    WITHOUT_POINTERS = 1
    WITH_POINTERS = 2


def _parts(node: Any) -> list[Any]:
    return operands(node) + [part for key, part in (node.get("namedSub") or {}).items() if key != SOURCE_LOCATION_KEY]


def _nodes(value: Any, own_sizes: Collection[str] = ()) -> Iterator[Any]:
    pending = [value]
    while pending:
        node = pending.pop()
        if isinstance(node, dict):
            yield node
            pending += operands(node)[:1] if _keeps_its_sizes(operands(node), own_sizes) else _parts(node)


def _keeps_its_sizes(call: list[Any], own_sizes: Collection[str]) -> bool:
    function = node_id(named_sub(call[0], IDENTIFIER_KEY)) if len(call) > 1 else None
    if function not in own_sizes:
        return False
    return function in ALLOCATORS or not any(_may_pass_a_size_on(node) for argument in call[1:] for node in _nodes(argument))


def _may_pass_a_size_on(node: Any) -> bool:
    if node_id(node) != SIDE_EFFECT_ID or node_id(named_sub(node, "statement")) == STATEMENT_EXPRESSION:
        return False
    target = str(node_id(named_sub(operands(node)[0], IDENTIFIER_KEY)) if operands(node) else "")
    return not target.rpartition("::")[2].startswith(OF_LEAN_C)


def _measured_types(value: Any, own_sizes: Collection[str] = ()) -> list[Any]:
    measured = [named_sub(node, SIZEOF_TYPE_KEY) for node in _nodes(value, own_sizes)]
    return [node for node in measured if node is not None]


def _addressed_objects(parts: Iterable[Any]) -> list[Any]:
    targets = [target for node in parts if node_id(node) == ADDRESS_ID for target in operands(node)]
    return [named_sub(target, "type") for target in targets if node_id(target) == SYMBOL_EXPRESSION_ID]


def _bytes(types: TypeSizes, node: Any) -> int:
    try:
        return -(-types.width(node) // BITS_PER_BYTE)
    except UnreadableType:
        return UNKNOWN_SIZE


def _members(types: TypeSizes, node: Any) -> list[Any]:
    if node_id(node) in EQUAL_PARTS:
        return operands(node)
    if node_id(node) not in RECORD_TAG_TYPES:
        return []
    return [named_sub(member, "type") for member in types.components(types.resolved(node))]


def _has_inner_bit_fields(types: TypeSizes, node: Any, outer: int = 0) -> bool:
    if node_id(node) == BIT_FIELD_TYPE:
        return outer > 1
    depth = outer + (node_id(node) in RECORD_TAG_TYPES)
    return any(_has_inner_bit_fields(types, member, depth) for member in _members(types, node))


def _bool_unit(types: TypeSizes, node: Any) -> int:
    if node_id(node) == BOOL_TYPE:
        return MORE_THAN_A_BYTE
    return max((_bool_unit(types, member) for member in _members(types, node)), default=0)


def _part_unit(types: TypeSizes, node: Any) -> int:
    return MORE_THAN_A_BYTE if _has_inner_bit_fields(types, node) else _bool_unit(types, node)


def _updated_unit(types: TypeSizes, node: Any) -> int:
    size = _bytes(types, node)
    if node_id(node) in SEQUENCE_TYPES:
        return max((_bytes(types, element) for element in _members(types, node)), default=0)
    if node_id(node) not in RECORD_TAG_TYPES or size == UNKNOWN_SIZE:
        return size
    whole = [member for member in _members(types, node) if node_id(node) != STRUCT_TAG or _bytes(types, member) == size]
    return max((_updated_unit(types, member) for member in whole), default=0)


def _element(types: TypeSizes, node: Any) -> int:
    return max(_updated_unit(types, node), _part_unit(types, node))


def _array_element(types: TypeSizes, node: Any) -> int:
    return max(_bytes(types, node), _part_unit(types, node))


def _starts(types: TypeSizes, node: Any) -> Iterator[tuple[Any, int]]:
    start = 0
    for member in _members(types, node):
        yield member, start
        start += types.width(member) if node_id(node) == STRUCT_TAG else 0


def _places(types: TypeSizes, node: Any, at: str) -> Iterator[tuple[Any, str]]:
    if node_id(node) in EQUAL_PARTS:
        element = _members(types, node)[0]
        yield element, f"({at} % {_bytes(types, element)})"
        return
    for member, start in _starts(types, node):
        yield member, f"({at} - {start // BITS_PER_BYTE})"


def _cuts(types: TypeSizes, node: Any, at: str) -> str:
    size = _bytes(types, node)
    if size < MORE_THAN_A_BYTE:
        return ""
    inside = " || ".join(cut for member, place in _places(types, node, at) if (cut := _cuts(types, member, place)))
    return f"({at} - 1 < {size - 1} && n > {size} - {at}{f' || {at} < {size} && ({inside})' if inside else ''})"


def _is_flexible(types: TypeSizes, node: Any) -> bool:
    return any(named_sub(member, FLEXIBLE_KEY) is not None for member in _members(types, node))


def _inside_a_value(types: TypeSizes, node: Any, at: str) -> str:
    if node_id(node) == COMPLEX_TYPE:
        return ALWAYS
    if _members(types, node):
        return " || ".join(inside for member, place in _places(types, node, at) if (inside := _inside_a_value(types, member, place)))
    size = _bytes(types, node)
    return f"{at} - 1 < {size - 1}" if size >= MORE_THAN_A_BYTE else ""


def _array_at_the_end(types: TypeSizes, node: Any) -> int:
    size = types.width(node)
    if node_id(node) in SEQUENCE_TYPES:
        return 0 if _array_element(types, _members(types, node)[0]) >= MORE_THAN_A_BYTE else size
    ends = [start + _array_at_the_end(types, member) for member, start in _starts(types, node) if start + types.width(member) == size]
    return min(ends, default=size)


def _end_of_bit_fields(types: TypeSizes, node: Any) -> int:
    if node_id(node) == BIT_FIELD_TYPE or node_id(node) in SEQUENCE_TYPES and _end_of_bit_fields(types, _members(types, node)[0]):
        return types.width(node)
    ends = [(start, _end_of_bit_fields(types, member)) for member, start in _starts(types, node)]
    return max((start + end for start, end in ends if end), default=0)


def _lossy_places(types: TypeSizes, node: Any) -> str:
    first, last = _end_of_bit_fields(types, node), _array_at_the_end(types, node)
    outside = f"at - {-(-first // BITS_PER_BYTE)} >= {max(last - first, 0) // BITS_PER_BYTE}" if first or last < types.width(node) else ""
    return " || ".join(filter(None, [outside, _inside_a_value(types, node, "at")]))


def _has_longer_parts(types: TypeSizes, node: Any) -> bool:
    return max(_updated_unit(types, node), _bool_unit(types, node)) >= MORE_THAN_A_BYTE


def _has_elements(types: TypeSizes, node: Any) -> bool:
    is_one_value = node_id(node) not in SEQUENCE_TYPES | RECORD_TAG_TYPES
    return is_one_value or _is_flexible(types, node) or _has_longer_parts(types, node)


def _cut_record(types: TypeSizes, node: Any, *, is_block: bool) -> tuple[str, str]:
    total = _bytes(types, node)
    where = f"size % {total} == 0" if is_block else f"size {'<=' if _is_flexible(types, node) else '=='} {total}"
    while node_id(node) in SEQUENCE_TYPES:
        node = operands(node)[0]
    size = _bytes(types, node)
    if size == UNKNOWN_SIZE or (total == UNKNOWN_SIZE and types.shifted_bit_fields(node)):
        return ANY_STORE
    return ALWAYS if total == UNKNOWN_SIZE else where, _cuts(types, node, f"(at % {size})") if _members(types, node) else ""


def _constant(argument: Any) -> int:
    *_, inner = without_casts(argument)
    if node_id(inner) in ARITHMETIC:
        return ARITHMETIC[node_id(inner)](map(_constant, operands(inner)))
    value = node_id(named_sub(inner, "value")) if node_id(inner) == CONSTANT_ID else None
    return int(value, HEXADECIMAL_BASE) if value and HEXADECIMAL_RE.fullmatch(value) else UNKNOWN_SIZE


def _allocated_element(types: TypeSizes, node: Any, object_size: int) -> int:
    return _element(types, node) if _bytes(types, node) == object_size else _array_element(types, node)


def _allocations(value: Any) -> Iterator[tuple[list[Any], bool]]:
    for call in function_references(value, ALLOCATORS):
        sizes = (call.arguments or ())[FIRST_SIZE_ARGUMENT.get(call.function, 0) :]
        yield list(sizes), call.function in HEAP_ALLOCATORS
    for node in _nodes(value):
        if node_id(named_sub(node, "statement")) == ALLOCATE_STATEMENT:
            yield operands(node)[:1], False


def _holds_a_pointer(types: TypeSizes, node: Any) -> bool:
    return node_id(node) == POINTER_TYPE or any(_holds_a_pointer(types, member) for member in _members(types, node))


def blocks_of_any_size(tables: Iterable[SymbolTable]) -> BlocksOfAnySize:
    sizes_are_open, elements = False, []
    for table in tables:
        types = TypeSizes(table)
        for symbol in table.values():
            if symbol.is_type or symbol.name.startswith(CPROVER_PREFIX):
                continue
            elements += [_holds_a_pointer(types, node) for node in _measured_types(symbol.value_node, SIZES_OF_LEAN_C)]
            sizes_are_open |= any(is_ours and (not sizes or prod(map(_constant, sizes)) >= UNKNOWN_SIZE) for sizes, is_ours in _allocations(symbol.value_node))
    if not sizes_are_open:
        return BlocksOfAnySize.NONE
    return BlocksOfAnySize.WITH_POINTERS if any(elements) else BlocksOfAnySize.WITHOUT_POINTERS


def _moved_types(value: Any) -> list[Any]:
    calls = function_references(value, {MOVING_ALLOCATOR})
    sizes = [size for call in calls for size in (call.arguments or ())[FIRST_SIZE_ARGUMENT[MOVING_ALLOCATOR] :]]
    return [node for size in sizes for node in _measured_types(size)]


def _longest(sizes: Iterable[int], most: int) -> int:
    return max(size for size in sizes if size <= most)


def object_sizes(tables: Iterable[SymbolTable]) -> ObjectSizes:
    listed = list(tables)
    defined = {symbol.name for table in listed for symbol in table.values() if symbol.has_value}
    named, blocks, elements, block_elements, other_objects = [1], [1], [0], [0], False
    measured_elements: list[int] = []
    moved = [LONGEST_NUMBER]
    cut_records: set[tuple[str, str]] = set()
    with_elements: set[int] = set()
    without_elements: set[int] = set()
    lossy_places: set[tuple[int, str]] = set()
    for table in listed:
        types = TypeSizes(table)
        for symbol in table.values():
            if symbol.is_type or symbol.name.startswith(CPROVER_PREFIX):
                continue
            value = symbol.value_node
            parts = list(_nodes(value))
            literals = [named_sub(node, "type") for node in parts if node_id(node) == COMPOUND_LITERAL_ID]
            for node in literals if symbol.type_id in TYPES_WITHOUT_AN_OBJECT else [symbol.type_node, *literals]:
                named.append(_bytes(types, node))
                other_objects |= named[-1] == UNKNOWN_SIZE
                size = UNKNOWN_SIZE if _is_flexible(types, node) else named[-1]
                (with_elements if _has_elements(types, node) else without_elements).add(size)
                cut_records.add(_cut_record(types, node, is_block=False))
            if symbol.type_id in SEQUENCE_TYPES | RECORD_TAG_TYPES:
                elements.append(_element(types, symbol.type_node))
            elements += [_element(types, node) for node in [*literals, *_addressed_objects(parts)]]
            measured = _measured_types(value, (ALLOCATORS | WRITERS) - defined | SIZES_OF_LEAN_C)
            whole = [node for node in (symbol.type_node, *literals) if node_id(node) in RECORD_TAG_TYPES]
            measured_elements += [_array_element(types, node) for node in measured]
            moved += [_array_element(types, node) for node in _moved_types(value)]
            for sizes, by_own_model in _allocations(value):
                blocks.append(prod(map(_constant, sizes)) if sizes else UNKNOWN_SIZE)
                other_objects |= not by_own_model
                allocated = [node for argument in sizes for node in _measured_types(argument)]
                block_elements += [_allocated_element(types, node, blocks[-1]) for node in allocated]
                measured += allocated
                whole += allocated
            cut_records.update(_cut_record(types, node, is_block=True) for node in measured)
            whole = [node for node in whole if _bytes(types, node) != UNKNOWN_SIZE and not _has_longer_parts(types, node)]
            lossy_places.update((_bytes(types, node), _lossy_places(types, node)) for node in whole)
    if max(blocks) >= UNKNOWN_SIZE:
        block_elements += measured_elements
    every_named_object_fits = max(named) <= CBMC_LONGEST_FLATTENED_ARRAY
    longest_block_element = _longest(block_elements, UNKNOWN_SIZE - 1)
    return ObjectSizes(
        longest_element=max(_longest(elements, UNKNOWN_SIZE - 1), longest_block_element),
        longest_block_element=longest_block_element,
        window=_longest(named + blocks, CBMC_LONGEST_FLATTENED_ARRAY),
        every_object_fits=every_named_object_fits and max(blocks) <= CBMC_LONGEST_FLATTENED_ARRAY,
        every_named_object_fits=every_named_object_fits,
        other_objects=other_objects,
        cut_records=frozenset(record for record in cut_records if record[1]),
        without_elements=frozenset() if UNKNOWN_SIZE in with_elements else frozenset(without_elements - with_elements - {UNKNOWN_SIZE}),
        lossy_places=frozenset(places for places in lossy_places if places[1]),
        long_elements_stay=longest_block_element > max(moved),
    )
