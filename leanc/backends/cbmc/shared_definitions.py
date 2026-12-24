from __future__ import annotations

from collections.abc import Iterable, Iterator, Mapping, Sequence
from dataclasses import dataclass
from itertools import combinations
from typing import Any

from leanc.backends.cbmc.symbol_table import (
    CODE_TYPE_ID,
    CPROVER_PREFIX,
    SOURCE_LOCATION_KEY,
    Symbol,
    SymbolTable,
    is_constant_type,
    named_sub,
    source_place,
)

__all__ = ["UnitTable", "detached_names", "differing_definitions", "external_definitions"]

ID_KEY = "id"
IDENTIFIER_KEY = "identifier"
TYPE_KEY = "type"
INCOMPLETE_KEY = "incomplete"
COMPOUND_LITERAL_ID = "compound_literal"
LOCATION_KEYS = frozenset({SOURCE_LOCATION_KEY, "#end_location"})
PARAMETER_NAME_KEYS = frozenset({"#base_name", "#identifier"})
ABSENT = "absent"


@dataclass(frozen=True)
class UnitTable:
    label: str
    symbols: SymbolTable


def external_definitions(table: SymbolTable) -> dict[str, Symbol]:
    return {name: symbol for name, symbol in table.items() if symbol.has_external_name and symbol.real_file and symbol.defines}


def _first_mismatch(left: Any, right: Any, ignored: frozenset[str], referenced: set[str], place: str) -> str | None:
    pending = [(left, right, place)]
    while pending:
        here, there, place = pending.pop()
        if isinstance(here, list) and isinstance(there, list) and len(here) == len(there):
            pending.extend((*pair, place) for pair in zip(here, there))
        elif isinstance(here, Mapping) and isinstance(there, Mapping):
            place = source_place(named_sub(here, SOURCE_LOCATION_KEY)) or place
            keys = [key for key in here if key not in ignored]
            if set(keys) != there.keys() - ignored:
                return place
            identifier = named_sub(here, IDENTIFIER_KEY)
            if here.get(ID_KEY) and isinstance(identifier, Mapping):
                referenced.add(str(identifier.get(ID_KEY)))
            pending.extend((here[key], there[key], place) for key in keys)
        elif here != there:
            return place
    return None


def _symbol_mismatch(here: Symbol, there: Symbol, referenced: set[str]) -> str | None:
    if here.file_local != there.file_local:
        return here.where()
    return _first_mismatch(here.type_node, there.type_node, LOCATION_KEYS, referenced, here.where()) or _first_mismatch(
        here.value_node, there.value_node, LOCATION_KEYS | PARAMETER_NAME_KEYS, referenced, here.where()
    )


def _incomplete_type(symbol: Symbol) -> bool:
    return symbol.is_type and named_sub(symbol.type_node, INCOMPLETE_KEY) is not None


def _literal_types(value: Any) -> Iterator[Any]:
    pending = [value]
    while pending:
        node = pending.pop()
        if isinstance(node, list):
            pending.extend(node)
        elif isinstance(node, Mapping):
            if node.get(ID_KEY) == COMPOUND_LITERAL_ID:
                yield named_sub(node, TYPE_KEY)
            pending.extend(node.values())


def _writable_object_of_one_file(symbol: Symbol) -> bool:
    if not symbol.static_lifetime or symbol.has_external_name:
        return False
    return not all(map(is_constant_type, (symbol.type_node, *_literal_types(symbol.value_node))))


def _shown(name: str, left: UnitTable, right: UnitTable) -> str:
    places = [
        f"{unit.label} {unit.symbols[name].where() if name in unit.symbols else ABSENT}" for unit in (left, right)
    ]
    return f"{name} ({', '.join(places)})"


def _first_difference(root: str, left: UnitTable, right: UnitTable, alike: set[str]) -> str | None:
    pending, compared = [root], set()
    while pending:
        name = pending.pop()
        here, there = left.symbols.get(name), right.symbols.get(name)
        if name in alike or name in compared or (here is None and there is None):
            continue
        if here is None or there is None:
            return f"it uses {_shown(name, left, right)}"
        if name != root and here.has_external_name and there.has_external_name:
            continue
        compared.add(name)
        if _incomplete_type(here) or _incomplete_type(there):
            continue
        referenced: set[str] = set()
        place = _symbol_mismatch(here, there, referenced)
        if place is not None:
            return f"{'' if name == root else f'it uses {_shown(name, left, right)}, which '}differs at {place}"
        pending.extend(sorted(referenced))
    alike |= compared
    return None


def _ways_to_own_copies(table: SymbolTable, alike: set[str]) -> set[str]:
    ways = {name for name in alike if _writable_object_of_one_file(table[name])}
    pending = list(ways)
    while pending:
        used = pending.pop()
        found = {name for name in alike - ways if used in table[name].value_symbols and not table[name].has_external_name}
        ways |= found
        pending.extend(found)
    return ways


def _outside_use(unit: UnitTable, alike: set[str], ways: set[str]) -> tuple[str, str] | None:
    for name, symbol in unit.symbols.items():
        used = ways & symbol.value_symbols
        if used and name not in alike and not name.startswith(CPROVER_PREFIX):
            return min(used), name
    return None


def _pair_differences(left: UnitTable, right: UnitTable, names: Iterable[str]) -> list[str]:
    found: list[str] = []
    alike: set[str] = set()
    for name in sorted(names):
        difference = _first_difference(name, left, right, alike)
        if difference is not None:
            found.append(f"{_shown(name, left, right)}: {difference}")
    ways = set() if found else _ways_to_own_copies(left.symbols, alike)
    for unit in (left, right) if ways else ():
        use = _outside_use(unit, alike, ways)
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


def detached_names(units: Sequence[UnitTable]) -> list[str]:
    found = []
    for name in sorted({name for unit in units for name in unit.symbols}):
        named = [(unit.label, unit.symbols[name]) for unit in units if name in unit.symbols]
        own = [f"{label} {symbol.where()}" for label, symbol in named if symbol.is_global_name and symbol.file_local and not symbol.is_type]
        shared = [f"{label} {symbol.where()}" for label, symbol in named if symbol.has_external_name]
        if own and len(shared) > 1:
            found.append(f"{name} (static: {', '.join(own)}; shared by {', '.join(shared)})")
    return found
