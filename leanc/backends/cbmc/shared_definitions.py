from __future__ import annotations

from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from itertools import combinations
from typing import Any

from leanc.backends.cbmc.symbol_table import (
    CODE_TYPE_ID,
    CPROVER_PREFIX,
    LOCAL_SCOPE_SEPARATOR,
    SOURCE_LOCATION_KEY,
    Symbol,
    SymbolTable,
)

__all__ = ["UnitTable", "differing_definitions", "external_definitions"]

ID_KEY = "id"
SUB_KEY = "sub"
NAMED_SUB_KEY = "namedSub"
IDENTIFIER_KEY = "identifier"
INCOMPLETE_KEY = "incomplete"
CONSTANT_KEY = "#constant"
ARRAY_TYPE_ID = "array"
LOCATION_KEYS = frozenset({SOURCE_LOCATION_KEY, "#end_location"})
ABSENT = "absent"


@dataclass(frozen=True)
class UnitTable:
    label: str
    symbols: SymbolTable


def external_definitions(table: SymbolTable) -> dict[str, Symbol]:
    return {name: symbol for name, symbol in table.items() if symbol.has_external_name and symbol.real_file and symbol.defines}


def _named(node: Any, key: str) -> Any:
    named = node.get(NAMED_SUB_KEY) if isinstance(node, Mapping) else None
    return named.get(key) if isinstance(named, Mapping) else None


def _same_content(left: Any, right: Any, referenced: set[str]) -> bool:
    pending = [(left, right)]
    while pending:
        here, there = pending.pop()
        if isinstance(here, list) and isinstance(there, list) and len(here) == len(there):
            pending.extend(zip(here, there))
        elif isinstance(here, Mapping) and isinstance(there, Mapping):
            keys = here.keys() - LOCATION_KEYS
            if keys != there.keys() - LOCATION_KEYS:
                return False
            identifier = _named(here, IDENTIFIER_KEY)
            if here.get(ID_KEY) and isinstance(identifier, Mapping):
                referenced.add(str(identifier.get(ID_KEY)))
            pending.extend((here[key], there[key]) for key in keys)
        elif here != there:
            return False
    return True


def _incomplete_type(symbol: Symbol) -> bool:
    return symbol.is_type and _named(symbol.type_node, INCOMPLETE_KEY) is not None


def _writable_object_of_one_file(symbol: Symbol, table: SymbolTable) -> bool:
    owner = table.get(symbol.name.split(LOCAL_SCOPE_SEPARATOR, 1)[0])
    if not symbol.static_lifetime or (owner is not None and not owner.file_local):
        return False
    held = symbol.type_node
    while isinstance(held, Mapping) and held.get(ID_KEY) == ARRAY_TYPE_ID and held.get(SUB_KEY):
        held = held[SUB_KEY][0]
    return _named(held, CONSTANT_KEY) is None


def _shown(name: str, left: UnitTable, right: UnitTable) -> str:
    places = [
        f"{unit.label} {unit.symbols[name].where() if name in unit.symbols else ABSENT}" for unit in (left, right)
    ]
    return f"{name} ({', '.join(places)})"


def _first_difference(root: str, left: UnitTable, right: UnitTable, reached: set[str]) -> str | None:
    pending, followed = [root], set()
    while pending:
        name = pending.pop()
        here, there = left.symbols.get(name), right.symbols.get(name)
        if name in followed or (here is None and there is None):
            continue
        followed.add(name)
        if here is None or there is None:
            return name
        if name != root and here.has_external_name and there.has_external_name:
            continue
        reached.add(name)
        if _incomplete_type(here) or _incomplete_type(there):
            continue
        referenced: set[str] = set()
        contents = [[symbol.file_local, symbol.type_node, symbol.value_node] for symbol in (here, there)]
        if not _same_content(*contents, referenced):
            return name
        pending.extend(referenced)
    return None


def _ways_to_own_copies(table: SymbolTable, reached: set[str]) -> set[str]:
    ways = {name for name in reached if _writable_object_of_one_file(table[name], table)}
    pending = list(ways)
    while pending:
        used = pending.pop()
        found = {name for name in reached - ways if used in table[name].value_symbols and not table[name].has_external_name}
        ways |= found
        pending.extend(found)
    return ways


def _outside_use(unit: UnitTable, reached: set[str], ways: set[str]) -> tuple[str, str] | None:
    for name, symbol in unit.symbols.items():
        used = ways & symbol.value_symbols
        if used and name not in reached and not name.startswith(CPROVER_PREFIX):
            return min(used), name
    return None


def _pair_differences(left: UnitTable, right: UnitTable, names: Iterable[str]) -> list[str]:
    found: list[str] = []
    reached: set[str] = set()
    for name in sorted(names):
        through = _first_difference(name, left, right, reached)
        if through is not None:
            reason = "" if through == name else f": it uses {_shown(through, left, right)}, which differs"
            found.append(_shown(name, left, right) + reason)
    ways = _ways_to_own_copies(left.symbols, reached)
    for unit in (left, right) if ways else ():
        use = _outside_use(unit, reached, ways)
        if use is not None:
            found.append(f"{_shown(use[0], left, right)}: each file has its own writable copy, and {use[1]} of {unit.label} also uses it")
    return found


def _functions(table: SymbolTable) -> set[str]:
    return {name for name, symbol in external_definitions(table).items() if symbol.type_id == CODE_TYPE_ID}


def differing_definitions(harness: UnitTable, editable: Sequence[UnitTable]) -> list[str]:
    defined = external_definitions(harness.symbols).keys()
    found = [
        item for unit in editable for item in _pair_differences(harness, unit, defined & external_definitions(unit.symbols).keys())
    ]
    for left, right in combinations(editable, 2):
        found += _pair_differences(left, right, _functions(left.symbols) & _functions(right.symbols))
    return found
