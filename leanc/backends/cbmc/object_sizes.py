from __future__ import annotations

import re
import sys
from collections.abc import Iterable, Iterator
from dataclasses import dataclass
from math import prod
from typing import Any

from leanc.backends.cbmc.function_references import FunctionReference, function_references, operands, without_casts
from leanc.backends.cbmc.symbol_records import SEQUENCE_TYPES, TypeSizes, UnreadableType
from leanc.backends.cbmc.symbol_table import (
    CODE_TYPE_ID, CPROVER_PREFIX, IDENTIFIER_KEY, SOURCE_LOCATION_KEY, SYMBOL_EXPRESSION_ID, SymbolTable, named_sub, node_id,
)
from leanc.rules.record_layout import BITS_PER_BYTE

__all__ = ["CBMC_LONGEST_FLATTENED_ARRAY", "ObjectSizes", "object_sizes"]

CBMC_LONGEST_FLATTENED_ARRAY = 1000
ALLOCATORS = frozenset({"malloc", "calloc", "realloc", "alloca", "__builtin_alloca", "__CPROVER_allocate"})
WRITERS = frozenset({"memcpy", "memmove", "memset", "__builtin_memset", "bzero", "memcmp"})
FIRST_SIZE_ARGUMENT = {"realloc": 1}
SIZEOF_TYPE_KEY = "#c_sizeof_type"
CONSTANT_ID = "constant"
ADDRESS_ID = "address_of"
STRUCT_TAG = "struct_tag"
ARITHMETIC = {"*": prod, "+": sum}
HEXADECIMAL_BASE = 16
HEXADECIMAL_RE = re.compile(r"[0-9A-Fa-f]+")
UNKNOWN_SIZE = sys.maxsize


@dataclass(frozen=True)
class ObjectSizes:
    largest_element: int
    largest_object: int | None


def _keeps_its_sizes(call: list[Any]) -> bool:
    return len(call) > 1 and node_id(named_sub(call[0], IDENTIFIER_KEY)) in ALLOCATORS | WRITERS


def _nodes(value: Any, sizes_of_calls: bool = True) -> Iterator[Any]:
    pending = [value]
    while pending:
        node = pending.pop()
        if isinstance(node, dict):
            yield node
            parts = operands(node)
            pending += parts if sizes_of_calls or not _keeps_its_sizes(parts) else parts[:1]
            pending += [part for key, part in (node.get("namedSub") or {}).items() if key != SOURCE_LOCATION_KEY]


def _measured_types(value: Any, sizes_of_calls: bool) -> list[Any]:
    measured = [named_sub(node, SIZEOF_TYPE_KEY) for node in _nodes(value, sizes_of_calls)]
    return [node for node in measured if node is not None]


def _addressed_objects(value: Any) -> list[Any]:
    targets = [target for node in _nodes(value) if node_id(node) == ADDRESS_ID for target in operands(node)]
    return [named_sub(target, "type") for target in targets if node_id(target) == SYMBOL_EXPRESSION_ID]


def _bytes(types: TypeSizes, node: Any) -> int:
    try:
        return -(-types.width(node) // BITS_PER_BYTE)
    except UnreadableType:
        return UNKNOWN_SIZE


def _constant(argument: Any) -> int:
    *_, inner = without_casts(argument)
    if node_id(inner) in ARITHMETIC:
        return ARITHMETIC[node_id(inner)](map(_constant, operands(inner)))
    value = node_id(named_sub(inner, "value")) if node_id(inner) == CONSTANT_ID else None
    return int(value, HEXADECIMAL_BASE) if value and HEXADECIMAL_RE.fullmatch(value) else UNKNOWN_SIZE


def _allocated(allocation: FunctionReference) -> int:
    sizes = (allocation.arguments or ())[FIRST_SIZE_ARGUMENT.get(allocation.function, 0) :]
    return prod(map(_constant, sizes)) if sizes else UNKNOWN_SIZE


def _element(types: TypeSizes, node: Any) -> int:
    if node_id(node) in SEQUENCE_TYPES:
        return max((_bytes(types, element) for element in operands(node)), default=0)
    return 0 if node_id(node) == STRUCT_TAG else _bytes(types, node)


def _allocated_element(types: TypeSizes, node: Any, object_size: int) -> int:
    return _element(types, node) if _bytes(types, node) == object_size else _bytes(types, node)


def object_sizes(tables: Iterable[SymbolTable]) -> ObjectSizes:
    elements, objects = [0], [1]
    for table in tables:
        types = TypeSizes(table)
        for symbol in table.values():
            if symbol.is_type or symbol.name.startswith(CPROVER_PREFIX):
                continue
            value = symbol.value_node
            if symbol.type_id in SEQUENCE_TYPES:
                elements.append(_element(types, symbol.type_node))
            if symbol.type_id != CODE_TYPE_ID:
                objects.append(_bytes(types, symbol.type_node))
            elements += [_element(types, node) for node in _addressed_objects(value)]
            elements += [_bytes(types, node) for node in _measured_types(value, sizes_of_calls=False)]
            for allocation in function_references(value, ALLOCATORS):
                objects.append(_allocated(allocation))
                measured = [node for argument in allocation.arguments or () for node in _measured_types(argument, sizes_of_calls=True)]
                elements += [_allocated_element(types, node, objects[-1]) for node in measured]
    largest_object = max(objects)
    return ObjectSizes(
        largest_element=max(size for size in elements if size != UNKNOWN_SIZE),
        largest_object=largest_object if largest_object <= CBMC_LONGEST_FLATTENED_ARRAY else None,
    )
