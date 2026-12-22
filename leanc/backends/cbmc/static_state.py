from __future__ import annotations

import posixpath
from collections.abc import Iterable
from typing import Any

from leanc.backends.cbmc.symbol_table import CODE_TYPE_ID, Symbol, SymbolTable

__all__ = ["editable_static_objects", "static_state_statement"]

CONSTANT_FLAG = "#constant"
TRUE_ID = "1"
ARRAY_TYPE_IDS = frozenset({"array", "vector"})


def _element_type(node: Any) -> Any:
    while isinstance(node, dict) and node.get("id") in ARRAY_TYPE_IDS and node.get("sub"):
        node = node["sub"][0]
    return node


def _is_constant(node: Any) -> bool:
    parts = [part for part in (node, _element_type(node)) if isinstance(part, dict)]
    return any(part.get("namedSub", {}).get(CONSTANT_FLAG, {}).get("id") == TRUE_ID for part in parts)


def _is_writable_static_object(symbol: Symbol) -> bool:
    return (
        symbol.static_lifetime
        and not symbol.extern
        and not symbol.is_type
        and symbol.type_id != CODE_TYPE_ID
        and not _is_constant(symbol.type_node)
    )


def editable_static_objects(table: SymbolTable, editable: Iterable[str]) -> list[str]:
    files = frozenset(posixpath.normpath(rel) for rel in editable)
    return sorted(
        f"{symbol.base_name} ({symbol.where()})"
        for symbol in table.values()
        if symbol.file and posixpath.normpath(symbol.file) in files and _is_writable_static_object(symbol)
    )


def static_state_statement(objects: list[str]) -> str:
    return (
        "the editable sources define non-const objects with static storage duration, which keep their values between "
        f"calls: {', '.join(objects)}; this bounded result covers only the call sequences the harness makes, starting "
        "from the initial values of these objects"
    )
