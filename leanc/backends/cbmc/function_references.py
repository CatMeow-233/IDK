from __future__ import annotations

from collections.abc import Collection, Iterator
from dataclasses import dataclass
from typing import Any

from leanc.backends.cbmc.symbol_table import IDENTIFIER_KEY, SOURCE_LOCATION_KEY, SYMBOL_EXPRESSION_ID, named_sub, node_id
from leanc.foundation.models import Location

__all__ = ["FunctionReference", "function_references", "operands", "without_casts"]

FUNCTION_CALL_STATEMENT = "function_call"


@dataclass(frozen=True)
class FunctionReference:
    function: str
    location: Location | None
    arguments: tuple[Any, ...] | None


def _location(node: Any) -> Location | None:
    place = named_sub(node, SOURCE_LOCATION_KEY)
    file, line = node_id(named_sub(place, "file")), node_id(named_sub(place, "line"))
    function = node_id(named_sub(place, "function"))
    return Location(file=file, line=int(line) if line and line.isdecimal() else None, function=function or None) if file else None


def operands(node: Any) -> list[Any]:
    sub = node.get("sub") if isinstance(node, dict) else None
    return sub if isinstance(sub, list) else []


def function_references(value: Any, names: Collection[str]) -> Iterator[FunctionReference]:
    pending = [(value, None)]
    while pending:
        node, arguments = pending.pop()
        if not isinstance(node, dict):
            continue
        name = node_id(named_sub(node, IDENTIFIER_KEY))
        if node_id(node) == SYMBOL_EXPRESSION_ID and name in names:
            yield FunctionReference(name, _location(node), arguments)
        parts = operands(node)
        is_call = node_id(named_sub(node, "statement")) == FUNCTION_CALL_STATEMENT and len(parts) > 1
        callee_arguments = tuple(operands(parts[1])) if is_call else None
        pending.extend((part, callee_arguments if position == 0 else None) for position, part in enumerate(parts))
        named = node.get("namedSub")
        if isinstance(named, dict):
            pending.extend((part, None) for key, part in named.items() if key != SOURCE_LOCATION_KEY)


def without_casts(node: Any) -> Iterator[Any]:
    while True:
        yield node
        parts = operands(node)
        if node_id(node) != "typecast" or len(parts) != 1:
            return
        node = parts[0]
