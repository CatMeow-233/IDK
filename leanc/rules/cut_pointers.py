from __future__ import annotations

from collections.abc import Callable, Collection, Iterable, Iterator

from leanc.rules.array_flows import uses_an_element_unseen
from leanc.rules.clang_nodes import ADDRESS_OF, CALL, MEMBER, UNARY_OPERATOR, Unit, inner
from leanc.rules.clang_tree import TRANSLATION_UNIT, typedefs_of, without_parentheses
from leanc.rules.pointer_bytes import WRITERS, library_name, pointee, start_of
from leanc.rules.pointer_stores import is_an_assignment, pointers_with_their_holders
from leanc.rules.pointer_sources import OTHER_TYPE, is_a_pointer, is_an_array
from leanc.rules.store_places import moved_elements

__all__ = ["may_cut_a_pointer"]

POINTER, ANYTHING = "*", "void"


def _is_an_address(node: dict) -> bool:
    return node["kind"] == UNARY_OPERATOR and node["opcode"] == ADDRESS_OF


def _names_a_single_member(address: dict) -> bool:
    if not _is_an_address(address):
        return False
    [place] = map(without_parentheses, inner(address))
    return place["kind"] == MEMBER and not (is_an_array(place) or is_a_pointer(place))


def _elements_behind_single_members(unit: Unit) -> Iterator[str]:
    for node in unit.nodes():
        is_a_place = _is_an_address(node) or (node.get("castKind") == OTHER_TYPE and is_a_pointer(node))
        if is_a_place and _names_a_single_member(start_of(node)):
            yield pointee(node)


def _writes_a_single_member(call: dict) -> bool:
    return call["kind"] == CALL and library_name(call) in WRITERS and _names_a_single_member(start_of(inner(call)[1]))


def _written_elements(unit: Unit) -> Iterator[str]:
    for node in filter(is_an_assignment, unit.nodes()):
        yield from (pointee(pointer) for pointer, _ in pointers_with_their_holders(inner(node)[0]) if is_a_pointer(pointer))


def _moved_elements(unit: Unit) -> Iterator[str]:
    return moved_elements(unit.nodes())


def _written_out(elements: Iterable[str], typedefs: dict[str, set[str]]) -> set[str]:
    pending, found = set(elements), set()
    while pending:
        element = pending.pop()
        found.add(element)
        pending |= typedefs.get(element, set()) - found
    return found


def may_cut_a_pointer(units: Iterable[Unit], array_flows: Collection[str]) -> bool:
    units = list(units)
    if any(_writes_a_single_member(node) for unit in units for node in unit.nodes()):
        return True
    typedefs = typedefs_of({"kind": TRANSLATION_UNIT, "inner": [declaration for unit in units for declaration in unit.declarations]})

    def among(elements: Callable[[Unit], Iterator[str]]) -> set[str]:
        return _written_out((element for unit in units for element in elements(unit) if POINTER not in element), typedefs)

    run_through = among(_written_elements) & among(_moved_elements)
    behind_members = among(_elements_behind_single_members) if run_through else set()
    return bool(run_through) and (uses_an_element_unseen(array_flows) or ANYTHING in behind_members or not behind_members.isdisjoint(run_through))
