from __future__ import annotations

import posixpath
from collections.abc import Iterable
from typing import Any

from leanc.backends.cbmc.symbol_table import Symbol, SymbolTable

__all__ = ["editable_static_objects", "static_state_statement"]

CONSTANT_FLAG = "#constant"
TRUE_ID = "1"
ARRAY_TYPE_IDS = frozenset({"array", "vector"})


def _is_constant(node: Any) -> bool:
    while isinstance(node, dict):
        if node.get("namedSub", {}).get(CONSTANT_FLAG, {}).get("id") == TRUE_ID:
            return True
        elements = node.get("sub") if node.get("id") in ARRAY_TYPE_IDS else None
        node = elements[0] if elements else None
    return False


def _is_writable_static_object(symbol: Symbol) -> bool:
    return symbol.static_lifetime and symbol.defines and not _is_constant(symbol.type_node)


def _defined_in(symbol: Symbol, files: frozenset[str]) -> bool:
    located_at_an_earlier_declaration = symbol.extern
    return located_at_an_earlier_declaration or (symbol.file is not None and posixpath.normpath(symbol.file) in files)


def editable_static_objects(units: Iterable[SymbolTable], editable: Iterable[str]) -> list[str]:
    files = frozenset(posixpath.normpath(rel) for rel in editable)
    return sorted(
        {
            f"{symbol.base_name} ({symbol.where()})"
            for table in units
            for symbol in table.values()
            if _is_writable_static_object(symbol) and _defined_in(symbol, files)
        }
    )


def static_state_statement(objects: list[str]) -> str:
    return (
        "the editable sources define non-const objects with static storage duration, which keep their values between "
        f"calls: {', '.join(objects)}; this bounded result covers only the call sequences the harness makes, starting "
        "from the initial values of these objects"
    )
