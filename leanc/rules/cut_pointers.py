from __future__ import annotations

import re
from collections.abc import Collection, Iterable, Iterator, Sequence
from itertools import chain, permutations, product
from typing import NamedTuple

from leanc.lang.clang_ast import RECORD_DECL
from leanc.rules.array_flows import has_an_open_array_in_front_of_more, uses_an_element_unseen
from leanc.rules.clang_nodes import (
    ADDRESS_OF, ARRAY_DECAY, CALL, COMPOUND_ASSIGNMENT, DEREFERENCE, MEMBER, REFERENCE, STEPS, SUBSCRIPT, UNARY_OPERATOR, Unit,
    called_function, follows_a_pointer, inner,
)
from leanc.rules.clang_tree import TRANSLATION_UNIT, spelled_type, without_parentheses
from leanc.rules.library_models import OWN_ALLOCATORS
from leanc.rules.pointer_bytes import COPIERS, UNION, Layouts, are_bytes, fields_of, holds_a_pointer, library_name, pointee, start_of
from leanc.rules.pointer_checks import code_of_assumptions, code_run_by_assumptions, points_to_data
from leanc.rules.pointer_sources import OTHER_TYPE, SUMS, is_a_pointer, is_an_array
from leanc.rules.pointer_stores import is_an_assignment
from leanc.rules.writable_literals import pointers_to, written_through

__all__ = ["may_cut_a_pointer"]

POINTER, PACKED = "*", frozenset({"PackedAttr", "MaxFieldAlignmentAttr"})
VARIABLE_ARGUMENT = "VAArgExpr"
HELD_BY_A_CHECK = frozenset({REFERENCE, SUBSCRIPT})
_OVERFLOW_CHECK_RE = re.compile(r"__builtin_\w+_overflow")


class _Change(NamedTuple):
    first: str
    second: str
    is_of_an_array: bool = False


def _place_of(address: dict) -> dict | None:
    return without_parentheses(inner(address)[0]) if address["kind"] == UNARY_OPERATOR and address["opcode"] == ADDRESS_OF else None


def _names_a_single_member(address: dict) -> bool:
    place = _place_of(address)
    is_held = place is None or place["kind"] in HELD_BY_A_CHECK or place.get("opcode") == DEREFERENCE
    return not (is_held or is_an_array(place) or is_a_pointer(place))


def _names_a_variable(address: dict) -> bool:
    place = _place_of(address)
    return place is not None and place["kind"] == REFERENCE


def _moved(node: dict) -> list[dict]:
    is_moved = node["kind"] in (SUBSCRIPT, COMPOUND_ASSIGNMENT) or node.get("opcode") in STEPS or (node.get("opcode") in SUMS and is_a_pointer(node))
    return list(filter(is_a_pointer, inner(node))) if is_moved else []


def _is_new(start: dict) -> bool:
    return start["kind"] == CALL and library_name(start) in OWN_ALLOCATORS


def _is_of_an_array(start: dict) -> bool:
    return start.get("castKind") == ARRAY_DECAY


def _writes_through_a_pointer(node: dict) -> bool:
    if is_an_assignment(node):
        return bool(pointers_to(inner(node)[0]))
    return node["kind"] == CALL and (called := called_function(node)) is not None and bool(written_through(called, inner(node)[1:]))


class _Program:
    def __init__(self, units: Sequence[Unit]) -> None:
        self.units = units
        self.layouts = Layouts(units)
        self.nodes = list(chain.from_iterable(unit.nodes() for unit in units))
        project = {None, *(name for unit in units for name in unit.functions)}
        self.library_calls = [node for node in self.nodes if node["kind"] == CALL and called_function(node) not in project]
        self.changes = list(self._changes())

    def _between_pointers(self, first: str, second: str) -> Iterator[_Change]:
        if not (self._holds_a_pointer(first) and self._holds_a_pointer(second)):
            return
        while first.endswith(POINTER) and second.endswith(POINTER):
            first, second = first[:-1].strip(), second[:-1].strip()
        if first != second:
            yield from (_Change(*pair) for pair in permutations((first, second)))

    def _changes(self) -> Iterator[_Change]:
        given_to_the_library = {id(argument) for call in self.library_calls for argument in inner(call)[1:]}
        for node in self.nodes:
            if node.get("castKind") == OTHER_TYPE and points_to_data(node) and id(node) not in given_to_the_library:
                start = start_of(node)
                first, second = pointee(start), pointee(node)
                if first.endswith(POINTER) and second.endswith(POINTER):
                    yield from self._between_pointers(first, second)
                elif not _is_new(start):
                    yield _Change(first, second, _is_of_an_array(start))
        for call in self.library_calls:
            if library_name(call) in COPIERS:
                yield from self._between_pointers(*(pointee(start_of(place)) for place in inner(call)[1:3]))
        read = {node.get("referencedMemberDecl") for node in self.nodes if node["kind"] == MEMBER}
        for union in (node for node in self.nodes if node["kind"] == RECORD_DECL and node.get("tagUsed") == UNION):
            members = {field["id"]: spelled_type(field["type"]) for field in fields_of(union)}
            for one, other in product(members.keys() & read, members):
                yield from self._between_pointers(members[one], members[other])

    def _holds_a_pointer(self, spelled: str) -> bool:
        return holds_a_pointer(self.layouts.of(spelled))

    def _lays_data_over_other_data(self, change: _Change) -> bool:
        first, second = self.layouts.of(change.first), self.layouts.of(change.second)
        if holds_a_pointer(first) or holds_a_pointer(second):
            return first == second and not self.layouts.name_one_record(change.first, change.second)
        return bool(first and second) and first != second and not are_bytes(second)

    def _names_its_own_type(self, node: dict) -> bool:
        if node["kind"] != VARIABLE_ARGUMENT:
            return False
        return points_to_data(node) if is_a_pointer(node) else self._holds_a_pointer(spelled_type(node["type"]))

    def lays_data_over_other_data(self) -> bool:
        into = [change for change in self.changes if not self.layouts.of(change.second)]
        out = [change for change in self.changes if not self.layouts.of(change.first)]
        through_void = (_Change(first.first, second.second) for first, second in product(into, out))
        return any(map(self._names_its_own_type, self.nodes)) or any(map(self._lays_data_over_other_data, chain(self.changes, through_void)))

    def moves_a_single_member(self) -> bool:
        members = {self.layouts.of(pointee(node)) for node in self.nodes if _names_a_single_member(node)}
        given = (start_of(argument) for call in self.library_calls for argument in inner(call)[1:] if points_to_data(argument))
        moved = chain(given, chain.from_iterable(map(_moved, self.nodes))) if members else ()
        used = {pointee(pointer) for pointer in moved if not _is_of_an_array(pointer)}
        return not members.isdisjoint(map(self.layouts.of, used.union(change.first for change in self.changes if not change.is_of_an_array)))

    def stores_a_result_unchecked(self) -> bool:
        checked = (call for call in self.library_calls if _OVERFLOW_CHECK_RE.fullmatch(called_function(call)))
        return any(not _names_a_variable(start_of(inner(call)[-1])) for call in checked)

    def runs_behind_the_last_array_of_a_member(self) -> bool:
        records = list(chain.from_iterable(self.layouts.records.values()))
        last = {fields_of(record)[-1]["id"] for record in records}
        held = (spelled_type(field["type"]) for record in records for field in fields_of(record))
        members = set().union(*(self.layouts.record_names(spelled) for spelled in held if POINTER not in spelled))
        for array in (part for node in self.nodes if node["kind"] == SUBSCRIPT for part in inner(node) if _is_of_an_array(part)):
            [place] = map(without_parentheses, inner(array))
            while place["kind"] == MEMBER and place.get("referencedMemberDecl") in last:
                [struct] = map(without_parentheses, inner(place))
                is_reached = place.get("isArrow") or (struct["kind"] != MEMBER and follows_a_pointer(struct))
                spelled = pointee(struct) if place.get("isArrow") else spelled_type(struct["type"])
                if is_reached and not members.isdisjoint(self.layouts.record_names(spelled)):
                    return True
                place = struct
        return False

    def writes_in_an_assumption(self) -> bool:
        unchecked = set().union(*(code_of_assumptions({"kind": TRANSLATION_UNIT, "inner": unit.declarations}) for unit in self.units))
        return any(id(node) in unchecked and _writes_through_a_pointer(node) for node in code_run_by_assumptions(self.units))

    def packs_a_pointer(self) -> bool:
        packed = (node for node in self.nodes if node["kind"] == RECORD_DECL and any(part["kind"] in PACKED for part in inner(node)))
        return any(self._holds_a_pointer(spelled_type(field["type"])) for record in packed for field in fields_of(record))


def may_cut_a_pointer(units: Iterable[Unit], array_flows: Collection[str]) -> bool:
    program = _Program(list(units))
    return (
        uses_an_element_unseen(array_flows)
        or has_an_open_array_in_front_of_more(array_flows)
        or program.runs_behind_the_last_array_of_a_member()
        or program.moves_a_single_member()
        or program.lays_data_over_other_data()
        or program.stores_a_result_unchecked()
        or program.writes_in_an_assumption()
        or program.packs_a_pointer()
    )
