from __future__ import annotations

from collections import Counter
from collections.abc import Collection, Sequence

from leanc.backends.cbmc.shared_definitions import UnitTable, holders_of_shared_names
from leanc.backends.cbmc.symbol_table import SymbolTable, without_link_suffix

__all__ = ["contested_names", "link_order", "names_of_several_symbols", "shared_names_of_library_helpers", "split_names"]

PREFIX_OF_THE_LIBRARY_HELPERS = "leanc_"
LIBRARY_LINKED_FIRST = "the library models of Lean C"


def _external_names(unit: UnitTable) -> set[str]:
    return {name for name, symbol in unit.symbols.items() if symbol.has_external_name}


def _private_names(unit: UnitTable, names: Collection[str]) -> set[str]:
    return {name for name in names if name in unit.symbols and not unit.symbols[name].has_external_name}


def contested_names(units: Sequence[UnitTable]) -> set[str]:
    shared = holders_of_shared_names(units)
    return set().union(*(_private_names(unit, shared) for unit in units))


def link_order(units: Sequence[UnitTable], linked_before: Sequence[UnitTable] = ()) -> list[int]:
    contested = contested_names([*linked_before, *units])
    joined = {name for unit in linked_before for name in _external_names(unit)}
    order, waiting = [], list(range(len(units)))
    while waiting:
        position = next((at for at in waiting if _private_names(units[at], contested) <= joined), waiting[0])
        waiting.remove(position)
        order.append(position)
        joined |= _external_names(units[position])
    return order


def _listed(name: str, units: Sequence[UnitTable]) -> list[str]:
    return [f"{unit.label} {unit.symbols[name].where()}" for unit in units]


def _described(name: str, private: Sequence[str], shared: Sequence[str]) -> str:
    return f"{name} (private in {', '.join(private)}; shared by {', '.join(shared)})"


def split_names(units_as_linked: Sequence[UnitTable]) -> list[str]:
    found = []
    for name in sorted(contested_names(units_as_linked)):
        holders = [unit for unit in units_as_linked if name in unit.symbols]
        private = [unit for unit in holders if _private_names(unit, [name])]
        if holders[0] in private:
            found.append(_described(name, _listed(name, private), _listed(name, [unit for unit in holders if unit not in private])))
    return found


def shared_names_of_library_helpers(units: Sequence[UnitTable]) -> list[str]:
    shared = holders_of_shared_names(units).items()
    return [
        _described(name, [LIBRARY_LINKED_FIRST], _listed(name, holders))
        for name, holders in shared if name.startswith(PREFIX_OF_THE_LIBRARY_HELPERS)
    ]


def names_of_several_symbols(linked: SymbolTable) -> list[str]:
    counted = Counter(without_link_suffix(name) for name, symbol in linked.items() if symbol.has_external_name)
    return sorted(name for name, symbols in counted.items() if symbols > 1)
