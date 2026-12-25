from __future__ import annotations

import re
import sys
from collections.abc import Collection, Iterable, Iterator
from dataclasses import dataclass
from math import prod
from typing import Any

from leanc.backends.cbmc.function_references import function_references, operands, without_casts
from leanc.backends.cbmc.symbol_records import RECORD_TAG_TYPES, SEQUENCE_TYPES, TypeSizes, UnreadableType
from leanc.backends.cbmc.symbol_table import (
    CODE_TYPE_ID, CPROVER_PREFIX, IDENTIFIER_KEY, SOURCE_LOCATION_KEY, SYMBOL_EXPRESSION_ID, SymbolTable, named_sub, node_id,
)
from leanc.rules.library_models import MOVING_ALLOCATOR, OWN_ALLOCATORS
from leanc.rules.record_layout import BITS_PER_BYTE

__all__ = ["ALLOCATORS", "CBMC_LONGEST_FLATTENED_ARRAY", "ObjectSizes", "object_sizes"]

CBMC_LONGEST_FLATTENED_ARRAY = 1000
HEAP_ALLOCATORS = OWN_ALLOCATORS | {MOVING_ALLOCATOR}
STACK_ALLOCATORS = frozenset({"alloca", "__builtin_alloca"})
ALLOCATORS = HEAP_ALLOCATORS | STACK_ALLOCATORS
WRITERS = frozenset({"memcpy", "memmove", "memset", "__builtin_memset", "bzero", "memcmp"})
FIRST_SIZE_ARGUMENT = {MOVING_ALLOCATOR: 1}
SIZEOF_TYPE_KEY = "#c_sizeof_type"
CONSTANT_ID = "constant"
ADDRESS_ID = "address_of"
SIDE_EFFECT_ID = "side_effect"
ALLOCATE_STATEMENT = "allocate"
STRUCT_TAG = "struct_tag"
BOOL_TYPE = "c_bool"
MORE_THAN_A_BYTE = 2
LONGEST_NUMBER = 8
TYPES_WITHOUT_AN_OBJECT = frozenset({CODE_TYPE_ID, "bool", "empty", "struct"})
ARITHMETIC = {"*": prod, "+": sum}
HEXADECIMAL_BASE = 16
HEXADECIMAL_RE = re.compile(r"[0-9A-Fa-f]+")
UNKNOWN_SIZE = sys.maxsize


@dataclass(frozen=True)
class ObjectSizes:
    longest_element: int
    longest_block_element: int
    window: int
    every_object_fits: bool
    every_named_object_fits: bool
    other_objects: bool
    long_elements_stay: bool = False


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
    return function in ALLOCATORS or all(node_id(node) != SIDE_EFFECT_ID for argument in call[1:] for node in _nodes(argument))


def _measured_types(value: Any, own_sizes: Collection[str] = ()) -> list[Any]:
    measured = [named_sub(node, SIZEOF_TYPE_KEY) for node in _nodes(value, own_sizes)]
    return [node for node in measured if node is not None]


def _addressed_objects(value: Any) -> list[Any]:
    targets = [target for node in _nodes(value) if node_id(node) == ADDRESS_ID for target in operands(node)]
    return [named_sub(target, "type") for target in targets if node_id(target) == SYMBOL_EXPRESSION_ID]


def _bytes(types: TypeSizes, node: Any) -> int:
    try:
        return -(-types.width(node) // BITS_PER_BYTE)
    except UnreadableType:
        return UNKNOWN_SIZE


def _members(types: TypeSizes, node: Any) -> list[Any]:
    if node_id(node) in SEQUENCE_TYPES:
        return operands(node)
    if node_id(node) not in RECORD_TAG_TYPES:
        return []
    return [named_sub(member, "type") for member in operands(named_sub(types.resolved(node), "components"))]


def _bool_unit(types: TypeSizes, node: Any) -> int:
    if node_id(node) == BOOL_TYPE:
        return MORE_THAN_A_BYTE
    return max((_bool_unit(types, member) for member in _members(types, node)), default=0)


def _updated_unit(types: TypeSizes, node: Any) -> int:
    size = _bytes(types, node)
    if node_id(node) in SEQUENCE_TYPES:
        return max((_bytes(types, element) for element in _members(types, node)), default=0)
    if node_id(node) not in RECORD_TAG_TYPES or size == UNKNOWN_SIZE:
        return size
    whole = [member for member in _members(types, node) if node_id(node) != STRUCT_TAG or _bytes(types, member) == size]
    return max((_updated_unit(types, member) for member in whole), default=0)


def _element(types: TypeSizes, node: Any) -> int:
    return max(_updated_unit(types, node), _bool_unit(types, node))


def _array_element(types: TypeSizes, node: Any) -> int:
    return max(_bytes(types, node), _bool_unit(types, node))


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
    moved, bools_in_blocks = [LONGEST_NUMBER], False
    for table in listed:
        types = TypeSizes(table)
        for symbol in table.values():
            if symbol.is_type or symbol.name.startswith(CPROVER_PREFIX):
                continue
            if symbol.type_id not in TYPES_WITHOUT_AN_OBJECT:
                named.append(_bytes(types, symbol.type_node))
                other_objects |= named[-1] == UNKNOWN_SIZE
            if symbol.type_id in SEQUENCE_TYPES | RECORD_TAG_TYPES:
                elements.append(_element(types, symbol.type_node))
            value = symbol.value_node
            elements += [_element(types, node) for node in _addressed_objects(value)]
            block_elements += [_array_element(types, node) for node in _measured_types(value, (ALLOCATORS | WRITERS) - defined)]
            bools_in_blocks |= any(_bool_unit(types, node) for node in _measured_types(value))
            moved += [_array_element(types, node) for node in _moved_types(value)]
            for sizes, by_own_model in _allocations(value):
                blocks.append(prod(map(_constant, sizes)) if sizes else UNKNOWN_SIZE)
                other_objects |= not by_own_model
                measured = [node for argument in sizes for node in _measured_types(argument)]
                block_elements += [_allocated_element(types, node, blocks[-1]) for node in measured]
    every_named_object_fits = max(named) <= CBMC_LONGEST_FLATTENED_ARRAY
    longest_block_element = _longest(block_elements, UNKNOWN_SIZE - 1)
    return ObjectSizes(
        longest_element=max(_longest(elements, UNKNOWN_SIZE - 1), longest_block_element),
        longest_block_element=longest_block_element,
        window=_longest(named + blocks, CBMC_LONGEST_FLATTENED_ARRAY),
        every_object_fits=every_named_object_fits and max(blocks) <= CBMC_LONGEST_FLATTENED_ARRAY,
        every_named_object_fits=every_named_object_fits,
        other_objects=other_objects,
        long_elements_stay=longest_block_element > max(moved) and not bools_in_blocks,
    )
