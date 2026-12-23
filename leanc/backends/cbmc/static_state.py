from __future__ import annotations

import posixpath
from collections.abc import Iterable
from typing import Any

from leanc.backends.cbmc.symbol_table import CODE_TYPE_ID, Symbol, SymbolTable
from leanc.rules.library_models import ERRNO_FUNCTION

__all__ = ["ERRNO", "editable_static_objects", "static_state_statement"]

CONSTANT_FLAG = "#constant"
TRUE_ID = "1"
ARRAY_TYPE_IDS = frozenset({"array", "vector"})
ERRNO = "errno (0 at program start)"


def _is_constant(node: Any) -> bool:
    while isinstance(node, dict):
        if node.get("namedSub", {}).get(CONSTANT_FLAG, {}).get("id") == TRUE_ID:
            return True
        elements = node.get("sub") if node.get("id") in ARRAY_TYPE_IDS else None
        node = elements[0] if elements else None
    return False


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
    symbols = [symbol for symbol in table.values() if symbol.file and posixpath.normpath(symbol.file) in files]
    objects = sorted(f"{symbol.base_name} ({symbol.where()})" for symbol in symbols if _is_writable_static_object(symbol))
    return [*objects, ERRNO] if any(ERRNO_FUNCTION in symbol.value_symbols for symbol in symbols) else objects


def static_state_statement(objects: list[str]) -> str:
    return (
        "the editable sources define non-const objects with static storage duration or use errno, which keep their values "
        f"between calls: {', '.join(objects)}; this bounded result covers only the call sequences the harness makes, starting "
        "from the initial values of these objects"
    )
