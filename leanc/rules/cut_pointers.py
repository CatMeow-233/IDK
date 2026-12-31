from __future__ import annotations

import re
from collections.abc import Collection, Iterable, Iterator, Sequence
from itertools import chain, combinations, islice, permutations, product
from typing import NamedTuple

from leanc.lang.clang_ast import RECORD_DECL
from leanc.rules.array_flows import has_a_hidden_type, has_an_open_array_in_front_of_more, uses_an_element_unseen
from leanc.rules.clang_nodes import (
    ADDRESS_OF, ARRAY_DECAY, CALL, COMPOUND_ASSIGNMENT, DEREFERENCE, MEMBER, REFERENCE, STEPS, SUBSCRIPT, UNARY_OPERATOR, Unit,
    called_function, inner,
)
from leanc.rules.clang_tree import TRANSLATION_UNIT, TYPEDEF_DECL, spelled_type, without_parentheses
from leanc.rules.known_forms import Doubt, unknown_forms
from leanc.rules.library_models import OWN_ALLOCATORS
from leanc.rules.loose_pointers import loose_pointers
from leanc.rules.pointer_bytes import (
    COPIERS, UNION, Layouts, are_bytes, fields_of, holds_a_pointer, library_name, names_of_other_types, pointee, start_of,
)
from leanc.rules.pointer_checks import code_of_assumptions, code_run_by_assumptions, points_to_data
from leanc.rules.pointer_sources import OTHER_TYPE, SUMS, is_a_pointer, is_an_array
from leanc.rules.pointer_stores import is_an_assignment
from leanc.rules.still_pointers import addresses_that_stay
from leanc.rules.writable_literals import pointers_to, written_through

__all__ = ["may_cut_a_pointer", "ways_to_cut_a_pointer"]

POINTER, PACKED, ALIGNED = "*", frozenset({"PackedAttr", "MaxFieldAlignmentAttr"}), frozenset({"AlignedAttr"})
VARIABLE_ARGUMENT = "VAArgExpr"
HELD_BY_A_CHECK = frozenset({REFERENCE, SUBSCRIPT})
NOT_READ = "Lean C could not read clang's trees of the program"
UNCHECKED_ELEMENT = "an element of an array in a struct is used where no check holds it in the array"
OPEN_ARRAY = "an array without a length stands in front of something else"
MOVED_MEMBER = "a pointer to one member may move to the members beside it"
ONE_PLACE_AS_TWO_TYPES = "one place is used as two types that hold their pointers in different places"
UNCHECKED_RESULT = "an overflow built-in stores its result through a pointer"
WRITTEN_IN_AN_ASSUMPTION = "an assumption writes through a pointer"
PACKED_POINTER = "a pointer stands in a packed type"
SHARED_NAME = "this name stands for a struct and for another type of the same file (give one of them another name)"
HIDDEN_TYPE = "a struct, union or enum is defined inside an expression, where clang's tree does not show its members"
_OVERFLOW_CHECK_RE = re.compile(r"__builtin_\w+_overflow")


class _Change(NamedTuple):
    first: str
    second: str
    is_of_an_array: bool = False
    is_behind_a_pointer: bool = False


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


def _has_an_attribute(declaration: dict, attributes: Collection[str]) -> bool:
    return any(part["kind"] in attributes for part in inner(declaration))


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
        self.kept_as_numbers: set[str] = set()
        self.changes = list(self._changes())
        for first, second in combinations(sorted(self.kept_as_numbers), 2):
            self.changes += self._between_pointers(first, second)

    def _between_pointers(self, first: str, second: str) -> Iterator[_Change]:
        if not (self._holds_a_pointer(first) and self._holds_a_pointer(second)):
            self._note_a_number(first, second)
            return
        while first.endswith(POINTER) and second.endswith(POINTER):
            first, second = first[:-1].strip(), second[:-1].strip()
        if first != second:
            yield from (_Change(*pair, is_behind_a_pointer=True) for pair in permutations((first, second)))

    def _note_a_number(self, first: str, second: str) -> None:
        if self.layouts.of(first) and self.layouts.of(second):
            self.kept_as_numbers.update(filter(self._holds_a_pointer, (first, second)))

    def _changes(self) -> Iterator[_Change]:
        given_to_the_library = {id(argument) for call in self.library_calls for argument in inner(call)[1:]}
        for node in self.nodes:
            if node.get("castKind") == OTHER_TYPE and points_to_data(node) and id(node) not in given_to_the_library:
                start = start_of(node)
                first, second = pointee(start), pointee(node)
                if first.endswith(POINTER) and second.endswith(POINTER):
                    yield from self._between_pointers(first, second)
                elif not _is_new(start):
                    self._note_a_number(first, second)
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

    def _name_one_type(self, first: str, second: str) -> bool:
        return first.count(POINTER) == second.count(POINTER) and self.layouts.name_one_record(first, second)

    def _lays_data_over_other_data(self, change: _Change) -> bool:
        first, second = self.layouts.of(change.first), self.layouts.of(change.second)
        if not (first and second):
            return False
        is_one_type = self._name_one_type(change.first, change.second)
        if holds_a_pointer(first) != holds_a_pointer(second):
            return change.is_behind_a_pointer
        if holds_a_pointer(first):
            return not is_one_type
        is_a_byte = len(second) == 1 and are_bytes(second)
        return not (is_a_byte or (first == second and is_one_type))

    def _names_its_own_type(self, node: dict) -> bool:
        if node["kind"] != VARIABLE_ARGUMENT:
            return False
        return points_to_data(node) if is_a_pointer(node) else self._holds_a_pointer(spelled_type(node["type"]))

    def lays_data_over_other_data(self) -> bool:
        into = [change for change in self.changes if not self.layouts.of(change.second)]
        out = [change for change in self.changes if not self.layouts.of(change.first)]
        through_void = (
            _Change(first.first, second.second, is_behind_a_pointer=first.is_behind_a_pointer or second.is_behind_a_pointer)
            for first, second in product(into, out)
        )
        return any(map(self._names_its_own_type, self.nodes)) or any(map(self._lays_data_over_other_data, chain(self.changes, through_void)))

    def moved_members(self) -> Iterator[dict]:
        addresses = list(filter(_names_a_single_member, self.nodes))
        still = addresses_that_stay(self.units, self.layouts.typedefs, addresses) if addresses else ()
        loose = [node for node in addresses if id(node) not in still]
        given = (start_of(argument) for call in self.library_calls for argument in inner(call)[1:] if points_to_data(argument))
        moved = chain(given, chain.from_iterable(map(_moved, self.nodes))) if loose else ()
        used = {pointee(pointer) for pointer in moved if not _is_of_an_array(pointer)}
        types = set(map(self.layouts.of, used.union(change.first for change in self.changes if not change.is_of_an_array)))
        return (node for node in loose if self.layouts.of(pointee(node)) in types)

    def results_stored_unchecked(self) -> Iterator[dict]:
        checked = (call for call in self.library_calls if _OVERFLOW_CHECK_RE.fullmatch(called_function(call)))
        return (call for call in checked if not _names_a_variable(start_of(inner(call)[-1])))

    def writes_in_an_assumption(self) -> Iterator[dict]:
        unchecked = set().union(*(code_of_assumptions({"kind": TRANSLATION_UNIT, "inner": unit.declarations}) for unit in self.units))
        return (node for node in code_run_by_assumptions(self.units) if id(node) in unchecked and _writes_through_a_pointer(node))

    def packed_pointers(self) -> Iterator[dict]:
        records = [node for node in self.nodes if node["kind"] == RECORD_DECL]
        packed = [field for record in records for field in fields_of(record) if _has_an_attribute(record, PACKED) or _has_an_attribute(field, PACKED)]
        packed += (node for node in self.nodes if node["kind"] == TYPEDEF_DECL and _has_an_attribute(node, ALIGNED))
        return (declared for declared in packed if self._holds_a_pointer(spelled_type(declared["type"])))


def _older_questions(units: Sequence[Unit], array_flows: Collection[str]) -> Iterator[Doubt]:
    program = _Program(units)
    at_a_place = {
        MOVED_MEMBER: program.moved_members(),
        UNCHECKED_RESULT: program.results_stored_unchecked(),
        WRITTEN_IN_AN_ASSUMPTION: program.writes_in_an_assumption(),
        PACKED_POINTER: program.packed_pointers(),
        SHARED_NAME: chain.from_iterable(names_of_other_types(unit.declarations).values() for unit in units),
    }
    of_the_program = {
        NOT_READ: not units,
        UNCHECKED_ELEMENT: uses_an_element_unseen(array_flows),
        OPEN_ARRAY: has_an_open_array_in_front_of_more(array_flows),
        ONE_PLACE_AS_TWO_TYPES: program.lays_data_over_other_data(),
        HIDDEN_TYPE: has_a_hidden_type(array_flows),
    }
    yield from (Doubt.about(why, node) for why, found in at_a_place.items() for node in islice(found, 1))
    yield from (Doubt(why) for why, is_found in of_the_program.items() if is_found)


def ways_to_cut_a_pointer(units: Iterable[Unit], array_flows: Collection[str]) -> Iterator[Doubt]:
    units = list(units)
    yield from unknown_forms(units)
    yield from loose_pointers(units)
    yield from _older_questions(units, array_flows)


def may_cut_a_pointer(units: Iterable[Unit], array_flows: Collection[str]) -> bool:
    return next(ways_to_cut_a_pointer(units, array_flows), None) is not None
